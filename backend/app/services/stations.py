"""Estaciones UC: resumen, filtros de listado y mercado cacheado/refrescado."""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import threading
from datetime import timedelta
from typing import Any

from app.config import load_config
from app.db import connection, ensure_db, utc_now_iso
from app.errors import ApiError
from app.services import universe
from app.services.commodities import display_name
from app.services.danger import danger_for_system
from app.services.freshness import age_since, classify_freshness, parse_timestamp, to_iso_utc
from app.sources import spansh

logger = logging.getLogger("etp.stations")

UNION_COSMOS = universe.UNION_COSMOS
SORT_OPTIONS = {"distance_ly", "name", "freshness", "danger", "distance_to_arrival_ls"}
MAX_CONCURRENT_REFRESHES = 4

_STATION_SELECT = """
SELECT st.*, sy.name AS system_name, sy.x AS system_x, sy.y AS system_y, sy.z AS system_z,
       sy.security AS system_security, sy.government AS system_government,
       sy.state AS system_state, sy.needs_permit AS system_needs_permit,
       sy.controlling_minor_faction_state AS system_faction_state,
       (SELECT MAX(m.quote_updated_at) FROM markets m WHERE m.market_id = st.market_id)
           AS quotes_updated_at,
       (SELECT m.source FROM markets m WHERE m.market_id = st.market_id
         ORDER BY m.quote_updated_at DESC LIMIT 1) AS quote_source
FROM stations st
JOIN systems sy ON sy.id64 = st.system_id64
"""


# ---------------------------------------------------------------------------
# Resumen de estación
# ---------------------------------------------------------------------------


def _parse_json_list(value: str | None) -> list[Any]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except ValueError:
        return []
    return parsed if isinstance(parsed, list) else []


def _distance(
    origin: dict[str, Any],
    x: Any,
    y: Any,
    z: Any,
) -> float | None:
    coords = (origin.get("x"), origin.get("y"), origin.get("z"), x, y, z)
    if any(not isinstance(value, (int, float)) or isinstance(value, bool) for value in coords):
        return None
    if not all(math.isfinite(float(value)) for value in coords):
        return None
    return math.dist(
        (float(origin["x"]), float(origin["y"]), float(origin["z"])),
        (float(x), float(y), float(z)),
    )


def _effective_market(row: Any) -> tuple[str | None, str | None]:
    """Fecha/fuente de la frescura efectiva: máximo entre estación y cotas."""
    station_dt = parse_timestamp(row["market_updated_at"])
    quote_dt = parse_timestamp(row["quotes_updated_at"])
    if station_dt is not None and (quote_dt is None or station_dt >= quote_dt):
        return to_iso_utc(station_dt), row["market_updated_source"]
    if quote_dt is not None:
        return to_iso_utc(quote_dt), row["quote_source"]
    return None, None


def _system_danger(row: Any) -> dict[str, Any]:
    return danger_for_system(
        {
            "security": row["system_security"],
            "government": row["system_government"],
            "controlling_minor_faction_state": row["system_faction_state"],
        }
    )


def station_summary(row: Any, origin: dict[str, Any] | None = None) -> dict[str, Any]:
    """Construye StationSummary con frescura y peligro derivados."""
    iso, source = _effective_market(row)
    freshness = classify_freshness(iso, source=source)
    requires_permit = bool(row["system_needs_permit"] or row["requires_permit"])
    system = {
        "id64": row["system_id64"],
        "name": row["system_name"],
        "security": row["system_security"],
        "government": row["system_government"],
        "state": row["system_state"],
        "needs_permit": requires_permit,
    }
    distance = None
    if origin is not None:
        distance = _distance(origin, row["system_x"], row["system_y"], row["system_z"])
    prohibited_keys = _parse_json_list(row["prohibited_commodities_json"])
    return {
        "station_key": row["station_key"],
        "market_id": row["market_id"],
        "name": row["name"],
        "type": row["type"],
        "system": system,
        "requires_permit": requires_permit,
        "distance_from_origin_ly": None if distance is None else round(distance, 2),
        "has_market": bool(row["has_market"]),
        "has_market_data": bool(row["has_market_data"]),
        "market_updated_at": freshness["market_updated_at"],
        "market_updated_source": (
            None if freshness["source"] == "unknown" else freshness["source"]
        ),
        "has_large_pad": bool(row["has_large_pad"]),
        "large_pads": row["large_pads"],
        "medium_pads": row["medium_pads"],
        "small_pads": row["small_pads"],
        "distance_to_arrival_ls": row["distance_to_arrival"],
        "is_planetary": bool(row["is_planetary"]),
        "is_player_owned": bool(row["is_player_owned"]),
        "is_dssa_carrier": bool(row["is_dssa_carrier"]),
        "carrier_name": row["carrier_name"],
        "carrier_docking_access": row["carrier_docking_access"],
        "prohibited_commodities": [display_name(key) or key for key in prohibited_keys],
        "services": _parse_json_list(row["services_json"]),
        "economies": _parse_json_list(row["economies_json"]),
        "visits": {
            "6h": row["visits_6h"],
            "24h": row["visits_24h"],
            "7d": row["visits_7d"],
            "30d": row["visits_30d"],
        },
        "trending_24h": row["trending_24h"],
        "freshness": freshness,
        "danger": _system_danger(row),
    }


def get_station_row(conn: sqlite3.Connection, market_id: int) -> Any | None:
    return conn.execute(
        _STATION_SELECT + " WHERE st.market_id = ?", (market_id,)
    ).fetchone()


def find_station_by_system_name(
    conn: sqlite3.Connection, system_name: str, station_name: str
) -> Any | None:
    return conn.execute(
        _STATION_SELECT
        + " WHERE sy.name = ? COLLATE NOCASE AND st.name = ? COLLATE NOCASE"
        " ORDER BY st.market_id LIMIT 1",
        (system_name[:128], station_name[:128]),
    ).fetchone()


def planner_station_rows(
    conn: sqlite3.Connection, faction: str = UNION_COSMOS
) -> list[Any]:
    """Estaciones UC con datos de mercado reales (candidatas para el planificador)."""
    return conn.execute(
        _STATION_SELECT
        + " WHERE st.controlling_minor_faction = ? AND st.has_market_data = 1"
        " AND st.market_id IS NOT NULL",
        (faction,),
    ).fetchall()


def stations_in_system(
    conn: sqlite3.Connection, system_id64: int, faction: str = UNION_COSMOS
) -> list[Any]:
    """Estaciones de la facción con datos de mercado en un sistema."""
    return conn.execute(
        _STATION_SELECT
        + " WHERE st.system_id64 = ? AND st.controlling_minor_faction = ?"
        " AND st.has_market_data = 1 AND st.market_id IS NOT NULL ORDER BY st.market_id",
        (system_id64, faction),
    ).fetchall()


def station_market_freshness(row: Any, now: Any = None) -> dict[str, Any]:
    """Frescura efectiva de una fila de estación (máximo entre estación y cotas)."""
    iso, source = _effective_market(row)
    return classify_freshness(iso, now=now, source=source)


def station_danger(row: Any) -> dict[str, Any]:
    return _system_danger(row)


def station_prohibited_keys(row: Any) -> list[str]:
    return [
        key
        for key in _parse_json_list(row["prohibited_commodities_json"])
        if isinstance(key, str)
    ]


def is_uc_market_station(row: Any) -> bool:
    return row["controlling_minor_faction"] == UNION_COSMOS and bool(
        row["has_market"] or row["has_market_data"]
    )


def get_station_detail(market_id: int) -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        row = get_station_row(conn, market_id)
    if row is None or not is_uc_market_station(row):
        raise ApiError(404, "NOT_FOUND", "Estación Union Cosmos con mercado no encontrada")
    payload = station_summary(row)
    payload["raw"] = _parse_raw(row["raw_json"])
    return payload


def _parse_raw(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Origen y listado
# ---------------------------------------------------------------------------


def _origin_payload(row: Any) -> dict[str, Any]:
    return {
        "id64": row["id64"],
        "name": row["name"],
        "x": row["x"],
        "y": row["y"],
        "z": row["z"],
    }


def resolve_origin(conn: sqlite3.Connection, origin: str | None) -> dict[str, Any]:
    """Resuelve el origen (system_id64/nombre) o usa el sistema actual del comandante."""
    if origin is not None and str(origin).strip():
        text = str(origin).strip()
        if text.lstrip("-").isdigit():
            row = conn.execute(
                "SELECT id64, name, x, y, z FROM systems WHERE id64 = ?", (int(text),)
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id64, name, x, y, z FROM systems WHERE name = ? COLLATE NOCASE"
                " ORDER BY id64 LIMIT 1",
                (text[:128],),
            ).fetchone()
        if row is None:
            raise ApiError(404, "NOT_FOUND", f"Sistema de origen no encontrado: {text[:128]}")
        return _origin_payload(row)

    state = conn.execute(
        "SELECT system_id64, system_name, x, y, z FROM commander_state"
        " ORDER BY received_at DESC LIMIT 1"
    ).fetchone()
    if state is None or (state["system_id64"] is None and not state["system_name"]):
        raise ApiError(
            400,
            "INVALID_REQUEST",
            "Indica un sistema de origen (origin=system_id64 o nombre);"
            " aún no hay estado del comandante.",
        )
    row = None
    if state["system_id64"] is not None:
        row = conn.execute(
            "SELECT id64, name, x, y, z FROM systems WHERE id64 = ?", (state["system_id64"],)
        ).fetchone()
    if row is None and state["system_name"]:
        row = conn.execute(
            "SELECT id64, name, x, y, z FROM systems WHERE name = ? COLLATE NOCASE"
            " ORDER BY id64 LIMIT 1",
            (state["system_name"],),
        ).fetchone()
    if row is not None:
        return _origin_payload(row)
    if state["x"] is not None and state["y"] is not None and state["z"] is not None:
        return {
            "id64": state["system_id64"],
            "name": state["system_name"],
            "x": state["x"],
            "y": state["y"],
            "z": state["z"],
        }
    raise ApiError(
        404,
        "NOT_FOUND",
        "El sistema actual del comandante no está sincronizado;"
        " indica otro origen o sincroniza Spansh.",
    )


def query_stations(
    conn: sqlite3.Connection,
    *,
    origin: dict[str, Any],
    faction: str,
    within_ly: float,
    has_market: bool | None,
    has_market_data: bool | None,
    age_limit_days: float | None,
    include_unknown_freshness: bool,
    requires_large_pad: bool,
    allow_planetary: bool,
    allow_player_owned: bool,
    allow_restricted_access: bool,
    allow_permit_systems: bool,
    allow_prohibited: bool,
    max_distance_to_arrival_ls: float | None,
    min_visits_30d: int | None,
    min_trending_24h: float | None,
    max_danger: int | None,
    system_id64: int | None,
    station_type: str | None,
    sort: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    clauses = ["st.controlling_minor_faction = ?"]
    params: list[Any] = [faction]
    if system_id64 is not None:
        clauses.append("st.system_id64 = ?")
        params.append(system_id64)
    if station_type:
        clauses.append("LOWER(st.type) = LOWER(?)")
        params.append(station_type)
    if has_market is not None:
        clauses.append("st.has_market = ?")
        params.append(1 if has_market else 0)
    if has_market_data is not None:
        clauses.append("st.has_market_data = ?")
        params.append(1 if has_market_data else 0)
    if requires_large_pad:
        clauses.append("st.has_large_pad = 1")
    if not allow_planetary:
        clauses.append("st.is_planetary = 0")
    if not allow_player_owned:
        clauses.append("st.is_player_owned = 0")
    elif not allow_restricted_access:
        clauses.append(
            "(st.is_player_owned = 0 OR st.carrier_docking_access IS NULL"
            " OR st.carrier_docking_access = 'All')"
        )
    if not allow_permit_systems:
        clauses.append("st.requires_permit = 0 AND sy.needs_permit = 0")
    if max_distance_to_arrival_ls is not None:
        clauses.append("st.distance_to_arrival IS NOT NULL AND st.distance_to_arrival <= ?")
        params.append(max_distance_to_arrival_ls)
    if min_visits_30d is not None:
        clauses.append("st.visits_30d IS NOT NULL AND st.visits_30d >= ?")
        params.append(min_visits_30d)
    if min_trending_24h is not None:
        clauses.append("st.trending_24h IS NOT NULL AND st.trending_24h >= ?")
        params.append(min_trending_24h)

    sql = _STATION_SELECT + " WHERE " + " AND ".join(clauses)
    rows = conn.execute(sql, params).fetchall()

    candidates: list[dict[str, Any]] = []
    has_prohibited = False
    for row in rows:
        distance = _distance(origin, row["system_x"], row["system_y"], row["system_z"])
        if distance is None or distance > within_ly:
            continue
        iso, source = _effective_market(row)
        freshness = classify_freshness(iso, source=source)
        status = freshness["status"]
        if status == "unknown":
            if not (include_unknown_freshness and age_limit_days is None):
                continue
        elif age_limit_days is not None and (freshness["age_days"] or 0) > age_limit_days:
            continue
        danger = _system_danger(row)
        if max_danger is not None:
            if danger["unknown"] or danger["score"] is None or danger["score"] > max_danger:
                continue
        if row["prohibited_commodities_json"]:
            has_prohibited = True
        summary = station_summary(row, origin)
        summary["freshness"] = freshness
        summary["danger"] = danger
        summary["distance_from_origin_ly"] = round(distance, 2)
        candidates.append(summary)

    candidates.sort(key=lambda item: _sort_key(item, sort))
    total = len(candidates)
    page = candidates[offset : offset + limit]

    warnings: list[str] = []
    if age_limit_days is None:
        warnings.append(
            "Sin límite de antigüedad: se incluyen datos antiguos y obsoletos."
        )
    elif age_limit_days > 90:
        warnings.append(
            "Límite de antigüedad mayor de 90 días: se incluyen datos obsoletos."
        )
    if include_unknown_freshness and age_limit_days is not None:
        warnings.append(
            "Las estaciones sin fecha de actualización no se incluyen"
            " cuando hay un límite de antigüedad."
        )
    if allow_prohibited is False and has_prohibited:
        warnings.append(
            "Algunas estaciones tienen commodities prohibidas; se excluirán como destino"
            " salvo allow_prohibited=true."
        )

    return {
        "count": total,
        "origin": origin,
        "within_ly": within_ly,
        "max_price_age_days": age_limit_days,
        "warnings": warnings,
        "stations": page,
    }


def _sort_key(item: dict[str, Any], sort: str) -> tuple[Any, ...]:
    name_key = ((item["name"] or "").casefold(), item["market_id"] or 0)
    if sort == "name":
        return name_key
    if sort == "freshness":
        freshness = item["freshness"]
        unknown = 1 if freshness["status"] == "unknown" else 0
        age = freshness["age_days"] if freshness["age_days"] is not None else math.inf
        return (unknown, age, *name_key)
    if sort == "danger":
        danger = item["danger"]
        unknown = 1 if danger["unknown"] or danger["score"] is None else 0
        score = danger["score"] if danger["score"] is not None else 10**9
        return (unknown, score, *name_key)
    if sort == "distance_to_arrival_ls":
        value = item["distance_to_arrival_ls"]
        return (1 if value is None else 0, value if value is not None else 0.0, *name_key)
    distance = item["distance_from_origin_ly"]
    return (math.inf if distance is None else distance, *name_key)


# ---------------------------------------------------------------------------
# Mercado: lectura cacheada y refresco con Spansh
# ---------------------------------------------------------------------------

_refresh_lock = threading.Lock()
_inflight: set[int] = set()


class RefreshBusyError(Exception):
    """Ya hay una actualización en curso o se alcanzó el límite de refrescos."""


def _market_rows(conn: sqlite3.Connection, market_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT m.commodity, m.buy_price, m.sell_price, m.supply, m.demand, m.category,"
        " m.quote_updated_at, m.source, m.fetched_at, c.display_name"
        " FROM markets m LEFT JOIN commodities c ON c.commodity_key = m.commodity"
        " WHERE m.market_id = ?"
        " ORDER BY COALESCE(c.display_name, m.commodity) COLLATE NOCASE, m.commodity",
        (market_id,),
    ).fetchall()


def _build_market_payload(
    station: Any,
    rows: list[sqlite3.Row],
    *,
    cached: bool,
    cache_stale: bool,
    error: str | None,
) -> dict[str, Any]:
    commodities: list[dict[str, Any]] = []
    export_commodities: list[str] = []
    import_commodities: list[str] = []
    newest_fetched = None
    newest_dt = None
    for row in rows:
        commodities.append(
            {
                "commodity": row["commodity"],
                "display_name": row["display_name"]
                or display_name(row["commodity"])
                or row["commodity"],
                "buy_price": row["buy_price"],
                "sell_price": row["sell_price"],
                "supply": row["supply"],
                "demand": row["demand"],
                "category": row["category"],
                "quote_updated_at": row["quote_updated_at"],
                "source": row["source"],
            }
        )
        if (row["buy_price"] or 0) > 0:
            export_commodities.append(row["commodity"])
        if (row["sell_price"] or 0) > 0 and (row["demand"] or 0) > 0:
            import_commodities.append(row["commodity"])
        fetched_dt = parse_timestamp(row["fetched_at"])
        if fetched_dt is not None and (newest_dt is None or fetched_dt > newest_dt):
            newest_dt = fetched_dt
            newest_fetched = to_iso_utc(fetched_dt)

    summary = station_summary(station)
    return {
        "station": summary,
        "freshness": summary["freshness"],
        "cached": cached,
        "cache_stale": cache_stale,
        "commodities": commodities,
        "export_commodities": export_commodities,
        "import_commodities": import_commodities,
        "updated_at": newest_fetched,
        "error": error,
    }


def refresh_station_market(market_id: int) -> int:
    """Consulta GET /api/station/{id} de Spansh y aplica detalle + mercado (dedupe en vuelo)."""
    with _refresh_lock:
        if market_id in _inflight or len(_inflight) >= MAX_CONCURRENT_REFRESHES:
            raise RefreshBusyError(
                "Ya hay una actualización en curso para esta estación o la cola está llena"
            )
        _inflight.add(market_id)
    try:
        with spansh.build_client() as client:
            record = client.get_station(market_id)
        if not isinstance(record, dict) or not record:
            raise spansh.SpanshError("Respuesta inválida de Spansh para la estación")
        now = utc_now_iso()
        with connection() as conn, conn:
            return universe.apply_station_detail(conn, market_id, record, now)
    finally:
        with _refresh_lock:
            _inflight.discard(market_id)


def load_market(
    market_id: int, *, force: bool = False, raise_on_busy: bool = False
) -> dict[str, Any]:
    """Devuelve el mercado cacheado; lo refresca si falta o supera el TTL (fallback cache_stale)."""
    ensure_db()
    with connection() as conn:
        station = get_station_row(conn, market_id)
        if station is None or not is_uc_market_station(station):
            raise ApiError(404, "NOT_FOUND", "Estación Union Cosmos con mercado no encontrada")
        rows = _market_rows(conn, market_id)

    has_cache = bool(rows)
    ttl_hours = float(load_config()["market_cache_ttl_hours"])
    newest_dt = None
    for row in rows:
        fetched_dt = parse_timestamp(row["fetched_at"])
        if fetched_dt is not None and (newest_dt is None or fetched_dt > newest_dt):
            newest_dt = fetched_dt
    age = age_since(newest_dt) if newest_dt is not None else None
    cache_expired = age is None or age > timedelta(hours=ttl_hours)

    need_fetch = force or not has_cache or cache_expired
    fetched_now = False
    error_message: str | None = None
    cache_stale = False

    if need_fetch:
        try:
            refresh_station_market(market_id)
            fetched_now = True
        except RefreshBusyError as exc:
            if raise_on_busy or not has_cache:
                raise ApiError(429, "RATE_LIMITED", str(exc)) from None
            error_message = "Actualización en curso; se muestra el último dato cacheado."
            cache_stale = True
        except spansh.SpanshError as exc:
            message = str(exc) or "error desconocido"
            logger.warning("No se pudo refrescar el mercado %s: %s", market_id, message)
            if not has_cache:
                raise ApiError(
                    502,
                    "UPSTREAM_ERROR",
                    "No se pudo obtener el mercado de la estación desde Spansh",
                    {"reason": message},
                ) from exc
            error_message = f"No se pudo actualizar desde Spansh: {message}"
            cache_stale = True

    with connection() as conn:
        station = get_station_row(conn, market_id)
        if station is None:
            raise ApiError(404, "NOT_FOUND", "Estación Union Cosmos con mercado no encontrada")
        fresh_rows = _market_rows(conn, market_id)
    return _build_market_payload(
        station,
        fresh_rows,
        cached=not fetched_now,
        cache_stale=cache_stale,
        error=error_message,
    )
