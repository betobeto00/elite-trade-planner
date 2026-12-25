"""Estado del comandante y overrides de simulación."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body

from app.db import connection, ensure_db
from app.errors import ApiError
from app.services.commander import (
    clear_simulation_overrides,
    get_commander_state,
    get_simulation_overrides,
    set_simulation_overrides,
    validate_simulation_overrides,
)

NO_STATE_MESSAGE = (
    "Aún no hay estado del comandante. Abre EDMC o inicia el juego y vuelve a intentarlo."
)

router = APIRouter(prefix="/api/commander", tags=["commander"])


def _state_with_overrides() -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        state = get_commander_state(conn)
        if state is None:
            raise ApiError(404, "NOT_FOUND", NO_STATE_MESSAGE)
        state["simulation_overrides"] = get_simulation_overrides(conn)
    return state


@router.get("/state")
def get_state() -> dict[str, Any]:
    """Estado actual del comandante; 404 si aún no hay evidencia."""
    return _state_with_overrides()


@router.put("/state/simulation")
def put_simulation(packet: Annotated[dict[str, Any], Body(...)]) -> dict[str, Any]:
    """Fija overrides de simulación (créditos, bodega, rango) sin tocar el estado real."""
    try:
        overrides = validate_simulation_overrides(packet)
    except ValueError as exc:
        raise ApiError(400, "INVALID_REQUEST", str(exc)) from exc
    ensure_db()
    with connection() as conn:
        if get_commander_state(conn) is None:
            raise ApiError(404, "NOT_FOUND", NO_STATE_MESSAGE)
        with conn:
            set_simulation_overrides(conn, overrides)
    return _state_with_overrides()


@router.delete("/state/simulation")
def delete_simulation() -> dict[str, Any]:
    """Limpia los overrides de simulación y devuelve el estado real."""
    ensure_db()
    with connection() as conn:
        if get_commander_state(conn) is None:
            raise ApiError(404, "NOT_FOUND", NO_STATE_MESSAGE)
        with conn:
            clear_simulation_overrides(conn)
    return _state_with_overrides()
