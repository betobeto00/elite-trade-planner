"""Estaciones UC y mercados: listado filtrado, detalle, mercado cacheado y refresco."""

from __future__ import annotations

import math
from typing import Annotated, Any

from fastapi import APIRouter, Query

from app.config import load_config
from app.db import connection, ensure_db
from app.errors import ApiError
from app.services import stations as stations_service

router = APIRouter(prefix="/api", tags=["stations"])


def _bad(message: str) -> ApiError:
    return ApiError(400, "INVALID_REQUEST", message)


def _number(raw: Any, name: str, *, low: float, high: float) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise _bad(f"'{name}' debe ser un número") from None
    if not math.isfinite(value) or value < low or value > high:
        raise _bad(f"'{name}' debe estar entre {low} y {high}")
    return value


def _optional_limit(raw: str | None, name: str, *, default: float | None) -> float | None:
    """None = usar valor por defecto; 'null'/'none' = sin límite; número = límite."""
    if raw is None:
        return default
    text = str(raw).strip().lower()
    if text in {"null", "none", ""}:
        return None
    return _number(text, name, low=0, high=36500)


@router.get("/stations")
def list_stations(
    faction: str | None = None,
    origin: str | None = None,
    within_ly: float | None = None,
    has_market: bool | None = None,
    has_market_data: bool | None = True,
    max_price_age_days: str | None = None,
    include_unknown_freshness: bool = False,
    requires_large_pad: bool | None = None,
    allow_planetary: bool | None = None,
    allow_player_owned: bool | None = None,
    allow_restricted_access: bool | None = None,
    allow_permit_systems: bool | None = None,
    allow_prohibited: bool | None = None,
    max_distance_to_arrival_ls: float | None = None,
    min_visits_30d: int | None = None,
    min_trending_24h: float | None = None,
    max_danger: str | None = None,
    system_id64: int | None = None,
    station_type: Annotated[str | None, Query(alias="type", max_length=64)] = None,
    limit: int | None = None,
    offset: int = 0,
    sort: str = "distance_ly",
) -> dict[str, Any]:
    """Lista estaciones UC con frescura, peligro y filtros de elegibilidad."""
    cfg = load_config()
    faction_value = "Union Cosmos" if faction is None else faction.strip()
    if not faction_value or len(faction_value) > 128:
        raise _bad("'faction' no es válida")
    within = _number(
        cfg["search_radius_ly"] if within_ly is None else within_ly,
        "within_ly",
        low=0.001,
        high=10000,
    )
    age_limit = _optional_limit(
        max_price_age_days, "max_price_age_days", default=cfg["max_price_age_days"]
    )
    max_danger_value = _optional_limit(max_danger, "max_danger", default=cfg["max_danger"])
    if max_danger_value is not None and max_danger_value > 100:
        raise _bad("'max_danger' debe estar entre 0 y 100")
    if max_distance_to_arrival_ls is not None and (
        not math.isfinite(max_distance_to_arrival_ls) or max_distance_to_arrival_ls < 0
    ):
        raise _bad("'max_distance_to_arrival_ls' debe ser un número >= 0")
    if min_visits_30d is not None and min_visits_30d < 0:
        raise _bad("'min_visits_30d' debe ser >= 0")
    if min_trending_24h is not None and (
        not math.isfinite(min_trending_24h) or min_trending_24h < 0
    ):
        raise _bad("'min_trending_24h' debe ser un número >= 0")
    if system_id64 is not None and system_id64 <= 0:
        raise _bad("'system_id64' debe ser un entero positivo")
    if sort not in stations_service.SORT_OPTIONS:
        raise _bad(
            "'sort' debe ser uno de: " + ", ".join(sorted(stations_service.SORT_OPTIONS))
        )
    limit_value = 50 if limit is None else limit
    if not (1 <= limit_value <= 200):
        raise _bad("'limit' debe estar entre 1 y 200")
    if offset < 0:
        raise _bad("'offset' debe ser >= 0")

    ensure_db()
    with connection() as conn:
        resolved_origin = stations_service.resolve_origin(conn, origin)
        return stations_service.query_stations(
            conn,
            origin=resolved_origin,
            faction=faction_value,
            within_ly=within,
            has_market=has_market,
            has_market_data=has_market_data,
            age_limit_days=age_limit,
            include_unknown_freshness=include_unknown_freshness,
            requires_large_pad=(
                bool(cfg["requires_large_pad"])
                if requires_large_pad is None
                else requires_large_pad
            ),
            allow_planetary=(
                bool(cfg["allow_planetary"]) if allow_planetary is None else allow_planetary
            ),
            allow_player_owned=(
                bool(cfg["allow_player_owned"])
                if allow_player_owned is None
                else allow_player_owned
            ),
            allow_restricted_access=(
                bool(cfg["allow_restricted_access"])
                if allow_restricted_access is None
                else allow_restricted_access
            ),
            allow_permit_systems=(
                bool(cfg["allow_permit_systems"])
                if allow_permit_systems is None
                else allow_permit_systems
            ),
            allow_prohibited=(
                bool(cfg["allow_prohibited"]) if allow_prohibited is None else allow_prohibited
            ),
            max_distance_to_arrival_ls=max_distance_to_arrival_ls,
            min_visits_30d=min_visits_30d,
            min_trending_24h=min_trending_24h,
            max_danger=(
                None if max_danger_value is None else int(round(max_danger_value))
            ),
            system_id64=system_id64,
            station_type=station_type.strip() if station_type else None,
            sort=sort,
            limit=limit_value,
            offset=offset,
        )


@router.get("/stations/{market_id}")
def get_station(market_id: int) -> dict[str, Any]:
    """Detalle de una estación UC con mercado."""
    return stations_service.get_station_detail(market_id)


@router.get("/stations/{market_id}/market")
def get_station_market(market_id: int) -> dict[str, Any]:
    """Mercado cacheado de la estación; lo refresca si falta o venció el TTL."""
    return stations_service.load_market(market_id)


@router.post("/stations/{market_id}/refresh")
def refresh_station_market(market_id: int) -> dict[str, Any]:
    """Fuerza consulta a Spansh del mercado (síncrono, con rate limit global)."""
    return stations_service.load_market(market_id, force=True, raise_on_busy=True)
