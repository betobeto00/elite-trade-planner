"""Cliente HTTP de Spansh: cola global <=1 req/s, reintentos con backoff y parseo tolerante."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx

from app.config import load_config

logger = logging.getLogger("etp.spansh")

BASE_URL = "https://www.spansh.co.uk/api/"
DEFAULT_TIMEOUT = 30.0
MAX_RETRIES = 3
MAX_BACKOFF_SECONDS = 10.0
MAX_RETRY_AFTER_SECONDS = 30.0
RETRY_STATUSES = {429, 500, 502, 503, 504}
USER_AGENT = "EliteTradePlanner/0.1 (local; +https://github.com/betobeto00/elite-trade-planner)"


class SpanshError(Exception):
    """Error de Spansh con código HTTP opcional y mensaje apto para el usuario."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


# Rate limiter global: todas las llamadas a Spansh del proceso comparten este reloj.
_limiter_lock = threading.Lock()
_last_request_at = 0.0


def _wait_for_slot(interval: float, sleep: Callable[[float], None]) -> None:
    """Espera lo necesario para respetar el intervalo mínimo global entre peticiones."""
    global _last_request_at
    with _limiter_lock:
        now = time.monotonic()
        wait = interval - (now - _last_request_at)
        if wait > 0:
            sleep(wait)
        _last_request_at = time.monotonic()


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        value = float(raw.strip())
    except ValueError:
        return None
    if value != value or value < 0:  # NaN o negativo
        return None
    return min(MAX_RETRY_AFTER_SECONDS, value)


def _configured_interval() -> float:
    try:
        configured = float(load_config()["spansh_min_interval_seconds"])
    except (OSError, ValueError, KeyError, TypeError):
        configured = 1.0
    return max(0.5, configured)


def _unwrap_record(data: dict[str, Any]) -> dict[str, Any]:
    record = data.get("record")
    return record if isinstance(record, dict) else data


class SpanshClient:
    """Cliente síncrono de solo lectura para Spansh (sin credenciales)."""

    def __init__(
        self,
        *,
        min_interval: float | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = MAX_RETRIES,
        sleep: Callable[[float], None] = time.sleep,
        base_url: str = BASE_URL,
    ) -> None:
        if min_interval is None:
            self.min_interval = _configured_interval()
        else:
            self.min_interval = max(0.0, float(min_interval))
        self.timeout = timeout
        self.transport = transport
        self.max_retries = max(0, int(max_retries))
        self.sleep = sleep
        self.base_url = base_url
        self._client: httpx.Client | None = None

    def __enter__(self) -> SpanshClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=self.transport,
                follow_redirects=False,
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
            )
        return self._client

    def _backoff(self, attempt: int, retry_after: float | None) -> None:
        if retry_after is not None:
            delay = retry_after
        else:
            delay = min(MAX_BACKOFF_SECONDS, 1.0 * (2**attempt))
        self.sleep(delay)

    def _request(self, method: str, path: str, *, json_body: Any = None) -> dict[str, Any]:
        last_error: SpanshError | None = None
        for attempt in range(self.max_retries + 1):
            _wait_for_slot(self.min_interval, self.sleep)
            try:
                client = self._http()
                if json_body is not None:
                    response = client.request(method, path, json=json_body)
                else:
                    response = client.request(method, path)
            except httpx.TimeoutException:
                last_error = SpanshError("Tiempo de espera agotado al consultar Spansh")
                if attempt < self.max_retries:
                    self._backoff(attempt, None)
                    continue
                raise last_error from None
            except httpx.HTTPError:
                last_error = SpanshError("No se pudo conectar con Spansh")
                if attempt < self.max_retries:
                    self._backoff(attempt, None)
                    continue
                raise last_error from None

            if response.status_code in RETRY_STATUSES:
                retry_after = _retry_after(response)
                last_error = SpanshError(
                    f"Spansh respondió {response.status_code}",
                    status_code=response.status_code,
                )
                if attempt < self.max_retries:
                    self._backoff(attempt, retry_after)
                    continue
                raise last_error
            if response.status_code >= 400:
                raise SpanshError(
                    f"Spansh rechazó la solicitud ({response.status_code})",
                    status_code=response.status_code,
                )
            try:
                data = response.json()
            except ValueError as exc:
                raise SpanshError("Respuesta no JSON de Spansh") from exc
            if not isinstance(data, dict):
                raise SpanshError("Respuesta inesperada de Spansh")
            return data
        raise last_error or SpanshError("Error consultando Spansh")

    def search_systems(self, *, faction: str, page: int = 0, size: int = 100) -> dict[str, Any]:
        body = {
            "filters": {"controlling_minor_faction": {"value": faction}},
            "size": size,
            "page": page,
        }
        return self._request("POST", "systems/search", json_body=body)

    def search_stations(self, *, faction: str, page: int = 0, size: int = 100) -> dict[str, Any]:
        body = {
            "filters": {"controlling_minor_faction": {"value": faction}},
            "size": size,
            "page": page,
        }
        return self._request("POST", "stations/search", json_body=body)

    def get_station(self, market_id: int) -> dict[str, Any]:
        return _unwrap_record(self._request("GET", f"station/{market_id}"))

    def get_system(self, id64: int) -> dict[str, Any]:
        return _unwrap_record(self._request("GET", f"system/{id64}"))


def build_client(**kwargs: Any) -> SpanshClient:
    """Fábrica usada por los servicios; los tests la sustituyen por un transporte simulado."""
    return SpanshClient(**kwargs)
