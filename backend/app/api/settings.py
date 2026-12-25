"""Ajustes no secretos y estado del puente."""

from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body

from app.config import apply_settings_patch, public_settings
from app.db import connection, ensure_db
from app.errors import ApiError
from app.services.freshness import age_since

logger = logging.getLogger("etp.settings")

BRIDGE_CONNECTED_WINDOW_SECONDS = 300

router = APIRouter(prefix="/api", tags=["settings"])


def bridge_status() -> dict[str, Any]:
    """Estado del puente sin exponer el token."""
    ensure_db()
    last_event_at: str | None = None
    with connection() as conn:
        row = conn.execute("SELECT MAX(received_at) AS last FROM ingest_events").fetchone()
        if row is not None:
            last_event_at = row["last"]
    connected = False
    if last_event_at:
        age = age_since(last_event_at)
        connected = age is not None and age.total_seconds() <= BRIDGE_CONNECTED_WINDOW_SECONDS
    return {
        "connected": connected,
        "last_event_at": last_event_at,
        "outbox_pending": 0,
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
