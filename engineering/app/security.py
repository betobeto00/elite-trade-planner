"""Seguridad local del módulo: loopback, Host confiable, cabeceras y logs."""

from __future__ import annotations

import ipaddress
import json
import logging
import time
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import cloud_mode, ensure_runtime_files, env_value

logger = logging.getLogger("etp.engineering.security")

TRUSTED_HOSTNAMES = {"127.0.0.1", "localhost", "::1"}
MAX_LOG_BYTES = 1_000_000
LOG_BACKUP_COUNT = 3
MAX_REQUEST_BYTES = 8 * 1024 * 1024
BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
RATE_LIMIT_WINDOW_SECONDS = 60.0
RATE_LIMIT_DEFAULT_PER_MINUTE = 120
RATE_LIMIT_HEAVY_PER_MINUTE = 20
HEAVY_PATH_PREFIXES = (
    "/api/builds/import",
    "/api/commander/refresh",
    "/api/catalog/refresh",
    "/api/auth/",
)

_log_state: dict[str, Any] = {"path": None, "file_handler": None}
_rate_hits: dict[tuple[str, str], deque[float]] = {}


def reset_rate_limiter() -> None:
    _rate_hits.clear()


def _rate_limit_setting(name: str, default: int) -> int:
    raw = env_value(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(1, min(value, 100000))


def _rate_limit_enabled() -> bool:
    raw = (env_value("ETP_RATE_LIMIT_ENABLED") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _rate_bucket(method: str, path: str) -> str | None:
    if not path.startswith("/api/"):
        return None
    if path.startswith("/api/auth/"):
        return "heavy"
    if method in BODY_METHODS and path.startswith(HEAVY_PATH_PREFIXES):
        return "heavy"
    return "api"


def _client_key(scope: Scope, headers: dict[bytes, bytes]) -> str:
    forwarded = headers.get(b"x-forwarded-for", b"").decode("latin-1")
    if forwarded.strip():
        return forwarded.split(",", 1)[0].strip() or "unknown"
    client = scope.get("client")
    return client[0] if client else "unknown"


def _check_rate_limit(
    scope: Scope, headers: dict[bytes, bytes], method: str, path: str
) -> tuple[bool, int]:
    """Devuelve ``(permitido, segundos_de_espera)``."""
    if not _rate_limit_enabled():
        return True, 0
    bucket = _rate_bucket(method, path)
    if bucket is None:
        return True, 0
    limit = _rate_limit_setting(
        "ETP_RATE_LIMIT_HEAVY_PER_MINUTE"
        if bucket == "heavy"
        else "ETP_RATE_LIMIT_PER_MINUTE",
        RATE_LIMIT_HEAVY_PER_MINUTE
        if bucket == "heavy"
        else RATE_LIMIT_DEFAULT_PER_MINUTE,
    )
    now = time.monotonic()
    key = (_client_key(scope, headers), bucket)
    hits = _rate_hits.setdefault(key, deque())
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    while hits and hits[0] <= cutoff:
        hits.popleft()
    if len(hits) >= limit:
        retry_after = max(1, int(RATE_LIMIT_WINDOW_SECONDS - (now - hits[0])) + 1)
        return False, retry_after
    hits.append(now)
    if len(_rate_hits) > 4096:
        stale = [item for item, values in _rate_hits.items() if not values]
        for item in stale:
            _rate_hits.pop(item, None)
    return True, 0


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    candidate = host.strip("[]")
    try:
        return ipaddress.ip_address(candidate).is_loopback
    except ValueError:
        return False


def hostname_from_header(value: str) -> str | None:
    text = value.strip().lower()
    if not text:
        return None
    if text.startswith("["):
        end = text.find("]")
        return text[1:end] if end > 1 else None
    if text.count(":") == 1:
        return text.split(":", 1)[0]
    if ":" in text:
        return None
    return text


class _UtcFormatter(logging.Formatter):
    converter = time.gmtime

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", self.converter(record.created))


def setup_logging() -> Path:
    log_path = ensure_runtime_files()["logs"] / "engineering.log"
    if _log_state["path"] == str(log_path) and _log_state["file_handler"] is not None:
        return log_path

    app_logger = logging.getLogger("etp.engineering")
    app_logger.setLevel(logging.INFO)
    app_logger.propagate = False
    for old in list(app_logger.handlers):
        app_logger.removeHandler(old)
        old.close()

    formatter = _UtcFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(
        log_path, maxBytes=MAX_LOG_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    app_logger.addHandler(file_handler)
    app_logger.addHandler(stream_handler)
    _log_state.update({"path": str(log_path), "file_handler": file_handler})
    return log_path


async def _buffer_limited_body(
    receive: Receive, max_bytes: int
) -> tuple[bytes, Receive] | None:
    chunks: list[bytes] = []
    total = 0
    while True:
        message = await receive()
        if message["type"] != "http.request":
            break
        chunk = message.get("body", b"")
        total += len(chunk)
        if total > max_bytes:
            return None
        chunks.append(chunk)
        if not message.get("more_body", False):
            break
    body = b"".join(chunks)
    delivered = False

    async def replay() -> Message:
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return body, replay


def _security_headers() -> list[tuple[bytes, bytes]]:
    connect_src = "'self'"
    if cloud_mode():
        supabase_url = env_value("SUPABASE_URL")
        if supabase_url:
            parsed = urlsplit(supabase_url)
            if parsed.scheme and parsed.netloc:
                connect_src = f"'self' {parsed.scheme}://{parsed.netloc}"
    csp = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src "
        + connect_src
        + "; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    return [
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"no-referrer"),
        (b"permissions-policy", b"geolocation=(), microphone=(), camera=()"),
        (b"content-security-policy", csp.encode("ascii")),
    ]


def _cache_control_for(path: str) -> bytes:
    if path.startswith("/api/"):
        return b"no-store"
    if path.startswith("/assets/"):
        return b"public, max-age=31536000, immutable"
    return b"no-cache"


def middleware_response(
    status: int,
    code: str,
    message: str,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[bytes, list[tuple[bytes, bytes]]]:
    body = json.dumps(
        {"error": {"code": code, "message": message, "details": {}}}, ensure_ascii=False
    ).encode("utf-8")
    headers = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"no-referrer"),
        (b"cache-control", b"no-store"),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    return body, headers


class SecurityMiddleware:
    """ASGI puro: exige cliente loopback y Host local, añade cabeceras y registra accesos."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_headers = {k.lower(): v for k, v in scope.get("headers", [])}
        if not cloud_mode():
            client = scope.get("client")
            client_host = client[0] if client else None
            if not is_loopback_host(client_host):
                body, headers = middleware_response(
                    403, "FORBIDDEN", "Solo se aceptan conexiones desde loopback (127.0.0.1)"
                )
                await send({"type": "http.response.start", "status": 403, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return

            host_header = request_headers.get(b"host", b"").decode("latin-1")
            hostname = hostname_from_header(host_header)
            if hostname not in TRUSTED_HOSTNAMES:
                body, headers = middleware_response(403, "INVALID_HOST", "Host no permitido")
                await send({"type": "http.response.start", "status": 403, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return

        method = scope.get("method", "GET")
        path = scope.get("path", "")

        allowed, retry_after = _check_rate_limit(
            scope, request_headers, method, path
        )
        if not allowed:
            body, headers = middleware_response(
                429,
                "RATE_LIMITED",
                "Demasiadas solicitudes; inténtalo de nuevo más tarde",
                [(b"retry-after", str(retry_after).encode("ascii"))],
            )
            await send({"type": "http.response.start", "status": 429, "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return

        content_length = request_headers.get(b"content-length")
        if content_length:
            try:
                length = int(content_length)
            except ValueError:
                length = 0
            if length > MAX_REQUEST_BYTES:
                body, headers = middleware_response(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    "El cuerpo de la solicitud es demasiado grande",
                )
                await send({"type": "http.response.start", "status": 413, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return

        if method in BODY_METHODS:
            buffered = await _buffer_limited_body(receive, MAX_REQUEST_BYTES)
            if buffered is None:
                body, headers = middleware_response(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    "El cuerpo de la solicitud es demasiado grande",
                )
                await send({"type": "http.response.start", "status": 413, "headers": headers})
                await send({"type": "http.response.body", "body": body})
                return
            _, receive = buffered

        status_holder = {"status": 500}
        started = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                headers = list(message.get("headers", []))
                existing = {key.lower() for key, _ in headers}
                additions = _security_headers()
                additions.append((b"cache-control", _cache_control_for(path)))
                additions.append(
                    (
                        b"x-response-time-ms",
                        f"{(time.perf_counter() - started) * 1000:.1f}".encode("ascii"),
                    )
                )
                for key, value in additions:
                    if key not in existing:
                        headers.append((key, value))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            if path != "/api/health":
                elapsed_ms = (time.perf_counter() - started) * 1000
                logger.info(
                    "%s %s -> %s %.1fms", method, path, status_holder["status"], elapsed_ms
                )
