"""Seguridad local: loopback, Host confiable, token de puente y logs redactados."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from fastapi import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import ensure_runtime_files, load_bridge
from app.errors import ApiError

logger = logging.getLogger("etp.security")

TRUSTED_HOSTNAMES = {"127.0.0.1", "localhost", "::1"}
MAX_LOG_BYTES = 1_000_000
LOG_BACKUP_COUNT = 3

_TOKEN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer ***"),
    (
        re.compile(r"(?i)(x-bridge-token|authorization)\s*[:=]\s*[\"']?[^\s\"',}]+"),
        r"\1=***",
    ),
    (
        re.compile(r"(?i)(token|api[_-]?key|password|secret)\s*[:=]\s*[\"']?[^\s\"',}]+"),
        r"\1=***",
    ),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "***"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "***"),
]

_log_state: dict[str, Any] = {"path": None, "file_handler": None, "stream_handler": None}


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    candidate = host.strip("[]")
    try:
        return ipaddress.ip_address(candidate).is_loopback
    except ValueError:
        return False


def _hostname_from_header(value: str) -> str | None:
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


def redact_text(text: str, token: str | None = None) -> str:
    """Elimina tokens y credenciales conocidas de un texto antes de escribirlo en logs."""
    result = text
    if token:
        result = result.replace(token, "***")
    for pattern, replacement in _TOKEN_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class RedactingFilter(logging.Filter):
    """Filtro de logging que redacta el mensaje final y elimina argumentos sensibles."""

    def __init__(self, token: str | None = None) -> None:
        super().__init__()
        self._token = token

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            redacted = redact_text(message, self._token)
            record.msg = redacted
            record.args = ()
            if record.exc_info:
                import traceback

                exception_text = "".join(traceback.format_exception(*record.exc_info))
                record.exc_text = redact_text(exception_text, self._token)
                record.exc_info = None
            elif record.exc_text:
                record.exc_text = redact_text(record.exc_text, self._token)
        except Exception:  # pragma: no cover - nunca romper por logging
            record.msg = "[mensaje de log suprimido]"
            record.args = ()
        return True


class _UtcFormatter(logging.Formatter):
    converter = time.gmtime

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", self.converter(record.created))


def setup_logging() -> Path:
    """Configura log rotado y redactado de la app; también protege handlers de uvicorn."""
    paths = ensure_runtime_files()
    log_path = paths["logs"] / "backend.log"
    token = load_bridge().get("token")
    redacting = RedactingFilter(token)

    for handler in logging.getLogger().handlers + logging.getLogger("uvicorn").handlers:
        existing = [f for f in handler.filters if isinstance(f, RedactingFilter)]
        if existing:
            for item in existing:
                item._token = token
        else:
            handler.addFilter(redacting)

    if _log_state["path"] == str(log_path) and _log_state["file_handler"] is not None:
        return log_path

    app_logger = logging.getLogger("etp")
    app_logger.setLevel(logging.INFO)
    app_logger.propagate = False
    for old in list(app_logger.handlers):
        app_logger.removeHandler(old)
        old.close()

    formatter = _UtcFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    from logging.handlers import RotatingFileHandler

    file_handler = RotatingFileHandler(
        log_path, maxBytes=MAX_LOG_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redacting)
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redacting)

    app_logger.addHandler(file_handler)
    app_logger.addHandler(stream_handler)
    _log_state.update(
        {"path": str(log_path), "file_handler": file_handler, "stream_handler": stream_handler}
    )
    return log_path


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def token_is_valid(provided: str | None, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(_digest(provided), _digest(expected))


def require_bridge_token(request: Request) -> None:
    """Dependencia FastAPI: exige exactamente una cabecera X-Bridge-Token válida."""
    values = request.headers.getlist("x-bridge-token")
    provided = values[0] if len(values) == 1 else None
    expected = load_bridge().get("token", "")
    if not token_is_valid(provided, expected):
        logger.warning(
            "Ingesta rechazada: token ausente o inválido (%s %s)",
            request.method,
            request.url.path,
        )
        raise ApiError(401, "UNAUTHORIZED", "Token de puente ausente o inválido")


def _middleware_response(
    status: int, code: str, message: str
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
    return body, headers


class SecurityMiddleware:
    """ASGI puro: exige loopback y Host local confiable, añade cabeceras y registra accesos."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_host = client[0] if client else None
        if not is_loopback_host(client_host):
            body, headers = _middleware_response(
                403, "FORBIDDEN", "Solo se aceptan conexiones desde loopback (127.0.0.1)"
            )
            await send({"type": "http.response.start", "status": 403, "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return

        request_headers = {k.lower(): v for k, v in scope.get("headers", [])}
        host_header = request_headers.get(b"host", b"").decode("latin-1")
        hostname = _hostname_from_header(host_header)
        if hostname not in TRUSTED_HOSTNAMES:
            body, headers = _middleware_response(403, "INVALID_HOST", "Host no permitido")
            await send({"type": "http.response.start", "status": 403, "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return

        method = scope.get("method", "GET")
        path = scope.get("path", "")
        status_holder = {"status": 500}
        started = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in headers}
                additions = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"geolocation=(), microphone=(), camera=()"),
                    (
                        b"content-security-policy",
                        b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                        b"img-src 'self' data:; connect-src 'self'; object-src 'none'; "
                        b"base-uri 'none'; frame-ancestors 'none'",
                    ),
                ]
                if path.startswith("/api/"):
                    additions.append((b"cache-control", b"no-store"))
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


def tail_log_lines(limit: int = 50) -> list[str]:
    """Últimas líneas del log de la app; ya están redactadas al escribirse."""
    log_path = ensure_runtime_files()["logs"] / "backend.log"
    if limit <= 0 or not log_path.is_file():
        return []
    from collections import deque

    try:
        with log_path.open("r", encoding="utf-8", errors="replace") as handle:
            lines = deque((line.rstrip("\n") for line in handle), maxlen=limit)
    except OSError:
        return []
    return [redact_text(line, load_bridge().get("token")) for line in lines]

