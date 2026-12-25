"""Ajustes no secretos y estado del puente."""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body

from app.config import apply_settings_patch, data_dir, public_settings
from app.db import connection, ensure_db
from app.errors import ApiError
from app.services.freshness import age_since

logger = logging.getLogger("etp.settings")

BRIDGE_CONNECTED_WINDOW_SECONDS = 300
OUTBOX_MAX_COUNT_BYTES = 4 * 1024 * 1024

router = APIRouter(prefix="/api", tags=["settings"])

_outbox_cache: dict[str, tuple[int, int, int]] = {}


def _outbox_pending() -> int:
    """Cuenta eventos pendientes del plugin; cachea por mtime/tamaño y limita la lectura."""
    path = data_dir() / "plugin_outbox.jsonl"
    try:
        stat = path.stat()
    except OSError:
        return 0
    key = str(path)
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _outbox_cache.get(key)
    if cached is not None and cached[:2] == stamp:
        return cached[2]
    count = 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            data = handle.read(OUTBOX_MAX_COUNT_BYTES)
        count = sum(1 for line in data.splitlines() if line.strip())
    except OSError:
        count = 0
    _outbox_cache[key] = (stamp[0], stamp[1], count)
    return count


def bridge_status() -> dict[str, Any]:
    """Estado del puente sin exponer el token."""
    ensure_db()
    last_event_at: str | None = None
    with connection() as conn:
        row = conn.execute(
            "SELECT MAX(received_at) AS last FROM ingest_events WHERE source = 'edmc'"
        ).fetchone()
        if row is not None:
            last_event_at = row["last"]
    connected = False
    if last_event_at:
        age = age_since(last_event_at)
        connected = age is not None and age.total_seconds() <= BRIDGE_CONNECTED_WINDOW_SECONDS
    return {
        "connected": connected,
        "last_event_at": last_event_at,
        "outbox_pending": _outbox_pending(),
    }


def _payload() -> dict[str, Any]:
    payload = public_settings()
    payload["bridge"] = bridge_status()
    return payload


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    """Devuelve ajustes no secretos; nunca tokens ni claves."""
    return _payload()


@router.put("/settings")
def put_settings(packet: Annotated[dict[str, Any], Body(...)]) -> dict[str, Any]:
    """Actualiza ajustes permitidos con lista blanca y validación de rangos."""
    try:
        apply_settings_patch(packet)
    except ValueError as exc:
        raise ApiError(400, "INVALID_REQUEST", str(exc)) from exc
    logger.info("Ajustes actualizados: %s", sorted(packet.keys()))
    return _payload()
