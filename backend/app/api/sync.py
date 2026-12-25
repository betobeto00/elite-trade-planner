"""Sincronización con Spansh: lanzar en segundo plano y consultar estado."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body

from app.errors import ApiError
from app.services import universe

router = APIRouter(prefix="/api/sync", tags=["sync"])

SYNC_KINDS = {"all", "systems", "stations"}


@router.post("/spansh", status_code=202)
def post_sync(
    packet: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """Lanza sincronización de sistemas/estaciones UC (no bloquea)."""
    kind = "all"
    if packet is not None:
        unknown = set(packet) - {"kind"}
        if unknown:
            raise ApiError(
                400,
                "INVALID_REQUEST",
                f"Campo no permitido: {', '.join(sorted(unknown))}",
            )
        kind = packet.get("kind", "all")
    if not isinstance(kind, str) or kind not in SYNC_KINDS:
        raise ApiError(400, "INVALID_REQUEST", "kind debe ser 'all', 'systems' o 'stations'")
    try:
        sync_id = universe.start_sync(kind)
    except universe.SyncInProgressError as exc:
        raise ApiError(409, "CONFLICT", str(exc)) from exc
    return {"sync_id": sync_id, "status": "running"}


@router.get("/status")
def get_sync_status() -> dict[str, Any]:
    """Estado de la sincronización en curso y del último intento (con progreso)."""
    return universe.sync_status()
