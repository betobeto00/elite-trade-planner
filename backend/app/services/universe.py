"""Universo Union Cosmos: normalización, upsert y sincronización con Spansh."""

from __future__ import annotations

import json
import logging
import math
import re
import sqlite3
import threading
from collections.abc import Callable
from typing import Any

from app.db import connection, ensure_db, utc_now_iso
from app.services.commodities import commodity_key
from app.services.freshness import parse_timestamp, to_iso_utc
from app.services.markets import SOURCE_RANK, normalize_market_items, upsert_market_rows
from app.sources import spansh

logger = logging.getLogger("etp.universe")

UNION_COSMOS = "Union Cosmos"
PAGE_SIZE = 100
MAX_SEARCH_PAGES = 500
_MAX_TEXT = 128
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_SLIM_EXCLUDE = {
    "market",
    "export_commodities",
    "import_commodities",
    "prohibited_commodities",
    "modules",
    "ships",
}

# ---------------------------------------------------------------------------
# Limpieza y normalización tolerante de campos de Spansh
# ---------------------------------------------------------------------------


def _clean_text(value: Any, max_len: int = _MAX_TEXT) -> str | None:
    if not isinstance(value, str):
        return None
    text = "".join(ch for ch in value if ch >= " " and ch != "\x7f").strip()
    text = " ".join(text.split())
    return text[:max_len] or None


def _clean_int(value: Any, low: int = 0, high: int = 2**63 - 1) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        value = int(value)
    elif isinstance(value, str):
        try:
            value = int(float(value.strip()))
        except ValueError:
            return None
    elif not isinstance(value, int):
        return None
    if value < low or value > high:
        return None
    return value


def _clean_float(
    value: Any, low: float | None = None, high: float | None = None
) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    if low is not None and number < low:
        return None
    if high is not None and number > high:
        return None
    return number


def _clean_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"1", "true", "yes", "y", "si", "sí"}:
            return True
    return False


def _clean_str_list(value: Any, *, max_items: int = 100, max_len: int = 128) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    seen: set[str] = set()
    for entry in value:
        if isinstance(entry, dict):
            entry = entry.get("name") or entry.get("Name") or entry.get("commodity")
        text = _clean_text(entry, max_len)
        if not text or text in seen:
            continue
        seen.add(text)
        items.append(text)
        if len(items) >= max_items:
            break
    return items


def _clean_commodity_keys(value: Any, max_items: int = 300) -> list[str]:
    """Convierte nombres de commodities de Spansh en claves canónicas sin duplicados."""
    if not isinstance(value, list):
        return []
    keys: list[str] = []
    seen: set[str] = set()
    for entry in value:
        if isinstance(entry, dict):
            entry = (
                entry.get("name")
                or entry.get("commodity")
                or entry.get("display_name")
                or entry.get("Name")
            )
        key = commodity_key(entry)
        if not key or key in seen:
            continue
        seen.add(key)
        keys.append(key)
        if len(keys) >= max_items:
            break
    return keys


def _slug(text: str) -> str:
    slug = _SLUG_RE.sub("-", text.lower()).strip("-")
    return slug[:80] or "sin-nombre"


def _slim_raw_json(raw: dict[str, Any]) -> str | None:
    """JSON reducido para diagnóstico; excluye listas grandes (mercado, módulos, naves)."""
    slim = {key: value for key, value in raw.items() if key not in _SLIM_EXCLUDE}
    try:
        text = json.dumps(slim, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return None
    return text if len(text) <= 8000 else None


def _first_not_none(raw: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = raw.get(key)
        if value is not None:
            return value
    return None


def normalize_system(raw: Any) -> dict[str, Any] | None:
    """Normaliza un sistema de systems/search o de GET /api/system/{id64}."""
    if not isinstance(raw, dict):
        return None
    id64 = _clean_int(_first_not_none(raw, "id64", "id"), 1, 2**62)
    name = _clean_text(raw.get("name"))
    coords = raw.get("coords") if isinstance(raw.get("coords"), dict) else {}
    x = _clean_float(_first_not_none(raw, "x") if raw.get("x") is not None else coords.get("x"))
    y = _clean_float(_first_not_none(raw, "y") if raw.get("y") is not None else coords.get("y"))
    z = _clean_float(_first_not_none(raw, "z") if raw.get("z") is not None else coords.get("z"))
    if id64 is None or name is None or x is None or y is None or z is None:
        return None
    return {
        "id64": id64,
        "name": name,
        "x": x,
        "y": y,
        "z": z,
        "security": _clean_text(raw.get("security"), 32),
        "government": _clean_text(raw.get("government"), 64),
        "primary_economy": _clean_text(raw.get("primary_economy"), 64),
        "state": _clean_text(raw.get("state"), 64),
        "population": _clean_int(raw.get("population"), 0, 10**15),
        "controlling_minor_faction": _clean_text(raw.get("controlling_minor_faction"), 128),
        "controlling_minor_faction_influence": _clean_float(
            raw.get("controlling_minor_faction_influence"), 0.0, 1.0
        ),
        "controlling_minor_faction_state": _clean_text(
            raw.get("controlling_minor_faction_state"), 64
        ),
        "needs_permit": 1 if _clean_bool(raw.get("needs_permit")) else 0,
        "known_permit": 1 if _clean_bool(raw.get("known_permit")) else 0,
        "power": _clean_text(raw.get("power"), 128),
        "power_state": _clean_text(raw.get("power_state"), 64),
        "thargoid_war_state": _clean_text(raw.get("thargoid_war_state"), 64),
        "source_updated_at": to_iso_utc(raw.get("updated_at")),
        "raw_json": _slim_raw_json(raw),
    }


def normalize_station(raw: Any) -> dict[str, Any] | None:
    """Normaliza una estación de stations/search (campos ausentes => None/False/0)."""
    if not isinstance(raw, dict):
        return None
    system_id64 = _clean_int(raw.get("system_id64"), 1, 2**62)
    name = _clean_text(raw.get("name"))
    if system_id64 is None or name is None:
        return None
    market_id = _clean_int(raw.get("market_id"), 1, 10**15)
    type_ = _clean_text(raw.get("type"), 64)
    is_dssa = _clean_bool(raw.get("is_dssa_carrier"))
    carrier_name = _clean_text(raw.get("carrier_name"))
    carrier_docking = _clean_text(raw.get("carrier_docking_access"), 32)
    is_player_owned = bool(
        is_dssa or carrier_name or (type_ is not None and "carrier" in type_.casefold())
    )
    prohibited = _clean_commodity_keys(raw.get("prohibited_commodities"))
    services = _clean_str_list(raw.get("services"), max_items=100)
    economies = _clean_str_list(raw.get("economies"), max_items=20)
    market_updated_at = to_iso_utc(raw.get("market_updated_at"))
    station_key = (
        f"spansh:{market_id}"
        if market_id is not None
        else f"spansh:nm:{system_id64}:{_slug(name)}"
    )
    return {
        "station_key": station_key,
        "market_id": market_id,
        "system_id64": system_id64,
        "name": name,
        "type": type_,
        "controlling_minor_faction": _clean_text(raw.get("controlling_minor_faction"), 128),
        "controlling_minor_faction_influence": _clean_float(
            raw.get("controlling_minor_faction_influence"), 0.0, 1.0
        ),
        "government": _clean_text(raw.get("government"), 64),
        "has_market": 1 if _clean_bool(raw.get("has_market")) else 0,
        "has_market_data": 0,
        "has_large_pad": 1 if _clean_bool(raw.get("has_large_pad")) else 0,
        "large_pads": _clean_int(raw.get("large_pads"), 0, 100000),
        "medium_pads": _clean_int(raw.get("medium_pads"), 0, 100000),
        "small_pads": _clean_int(raw.get("small_pads"), 0, 100000),
        "distance_to_arrival": _clean_float(raw.get("distance_to_arrival"), 0.0, 10_000_000.0),
        "is_planetary": 1 if _clean_bool(raw.get("is_planetary")) else 0,
        "is_player_owned": 1 if is_player_owned else 0,
        "is_dssa_carrier": 1 if is_dssa else 0,
        "carrier_name": carrier_name,
        "carrier_docking_access": carrier_docking,
        "requires_permit": 0,
        "prohibited_commodities_json": (
            json.dumps(prohibited, separators=(",", ":")) if prohibited else None
        ),
        "visits_6h": _clean_int(raw.get("visits_6h"), 0, 10**15),
        "visits_24h": _clean_int(raw.get("visits_24h"), 0, 10**15),
        "visits_7d": _clean_int(raw.get("visits_7d"), 0, 10**15),
        "visits_30d": _clean_int(raw.get("visits_30d"), 0, 10**15),
        "visits_all_time": _clean_int(raw.get("visits_all_time"), 0, 10**15),
        "trending_24h": _clean_float(raw.get("trending_24h")),
        "primary_economy": _clean_text(raw.get("primary_economy"), 64),
        "services_json": (
            json.dumps(services, ensure_ascii=False, separators=(",", ":")) if services else None
        ),
        "economies_json": (
            json.dumps(economies, ensure_ascii=False, separators=(",", ":")) if economies else None
        ),
        "market_updated_at": market_updated_at,
        "market_updated_source": "spansh" if market_updated_at else None,
        "source_updated_at": to_iso_utc(raw.get("updated_at")),
        "raw_json": _slim_raw_json(raw),
    }


# ---------------------------------------------------------------------------
# Upsert
# ---------------------------------------------------------------------------

_SYSTEM_COLUMNS = (
    "id64",
    "name",
    "x",
    "y",
    "z",
    "security",
    "government",
    "primary_economy",
    "state",
    "population",
    "controlling_minor_faction",
    "controlling_minor_faction_influence",
    "controlling_minor_faction_state",
    "needs_permit",
    "known_permit",
    "power",
    "power_state",
    "thargoid_war_state",
    "source_updated_at",
    "raw_json",
)

_STATION_COLUMNS = (
    "station_key",
    "market_id",
    "system_id64",
    "name",
    "type",
    "controlling_minor_faction",
    "controlling_minor_faction_influence",
    "government",
    "has_market",
    "has_market_data",
    "has_large_pad",
    "large_pads",
    "medium_pads",
    "small_pads",
    "distance_to_arrival",
    "is_planetary",
    "is_player_owned",
    "is_dssa_carrier",
    "carrier_name",
    "carrier_docking_access",
    "requires_permit",
    "prohibited_commodities_json",
    "visits_6h",
    "visits_24h",
    "visits_7d",
    "visits_30d",
    "visits_all_time",
    "trending_24h",
    "primary_economy",
    "services_json",
    "economies_json",
    "market_updated_at",
    "market_updated_source",
    "source_updated_at",
    "raw_json",
)


def upsert_system(conn: sqlite3.Connection, row: dict[str, Any], now: str) -> None:
    columns = ", ".join(_SYSTEM_COLUMNS)
    placeholders = ", ".join("?" for _ in _SYSTEM_COLUMNS)
    updates = ", ".join(f"{col} = excluded.{col}" for col in _SYSTEM_COLUMNS if col != "id64")
    updates += (
        ", source_updated_at = COALESCE(excluded.source_updated_at, systems.source_updated_at)"
        ", raw_json = COALESCE(excluded.raw_json, systems.raw_json)"
        ", synced_at = excluded.synced_at"
    )
    conn.execute(
        f"INSERT INTO systems({columns}, synced_at) VALUES ({placeholders}, ?)"
        f" ON CONFLICT(id64) DO UPDATE SET {updates}",
        [row.get(col) for col in _SYSTEM_COLUMNS] + [now],
    )


def _find_station(conn: sqlite3.Connection, row: dict[str, Any]) -> sqlite3.Row | None:
    market_id = row.get("market_id")
    if market_id is not None:
        existing = conn.execute(
            "SELECT * FROM stations WHERE market_id = ?", (market_id,)
        ).fetchone()
        if existing is not None:
            return existing
    existing = conn.execute(
        "SELECT * FROM stations WHERE station_key = ?", (row["station_key"],)
    ).fetchone()
    if existing is not None:
        return existing
    return conn.execute(
        "SELECT * FROM stations WHERE system_id64 = ? AND name = ?",
        (row["system_id64"], row["name"]),
    ).fetchone()


def upsert_station(
    conn: sqlite3.Connection,
    row: dict[str, Any],
    *,
    now: str,
    system_needs_permit: bool,
) -> tuple[str, int]:
    """Inserta o actualiza una estación. Devuelve (station_key final, has_market_data final).

    Nunca sustituye un mercado más reciente (EDMC/EDDN/Spansh) por uno más viejo.
    """
    data = dict(row)
    data["requires_permit"] = 1 if system_needs_permit else 0
    existing = _find_station(conn, data)
    if existing is None:
        columns = ", ".join(_STATION_COLUMNS)
        placeholders = ", ".join("?" for _ in _STATION_COLUMNS)
        conn.execute(
            f"INSERT INTO stations({columns}, synced_at) VALUES ({placeholders}, ?)",
            [data.get(col) for col in _STATION_COLUMNS] + [now],
        )
        return str(data["station_key"]), int(data.get("has_market_data") or 0)

    old_dt = parse_timestamp(existing["market_updated_at"])
    new_dt = parse_timestamp(data.get("market_updated_at"))
    keep_old = False
    if old_dt is not None:
        if new_dt is None or old_dt > new_dt:
            keep_old = True
        elif old_dt == new_dt:
            old_rank = SOURCE_RANK.get(existing["market_updated_source"] or "", 0)
            new_rank = SOURCE_RANK.get(data.get("market_updated_source") or "", 0)
            if old_rank >= new_rank:
                keep_old = True
    if keep_old:
        data["market_updated_at"] = existing["market_updated_at"]
        data["market_updated_source"] = existing["market_updated_source"]
    has_data = 1 if (existing["has_market_data"] or data.get("has_market_data")) else 0
    data["has_market_data"] = has_data
    if data.get("raw_json") is None and existing["raw_json"]:
        data["raw_json"] = existing["raw_json"]
    if data.get("source_updated_at") is None and existing["source_updated_at"]:
        data["source_updated_at"] = existing["source_updated_at"]

    set_columns = [col for col in _STATION_COLUMNS if col != "station_key"]
    assignments = ", ".join(f"{col} = ?" for col in set_columns)
    conn.execute(
        f"UPDATE stations SET {assignments}, synced_at = ? WHERE station_key = ?",
        [data.get(col) for col in set_columns] + [now, existing["station_key"]],
    )
    return str(data["station_key"]), has_data


def _detail_updates(record: dict[str, Any], existing: sqlite3.Row) -> dict[str, Any]:
    """Campos de estación actualizables desde el detalle GET /api/station/{id}."""
    updates: dict[str, Any] = {}
    if "type" in record:
        updates["type"] = _clean_text(record.get("type"), 64)
    if "has_market" in record:
        updates["has_market"] = 1 if _clean_bool(record.get("has_market")) else 0

    simple: tuple[tuple[str, str, Callable[[Any], Any]], ...] = (
        ("has_large_pad", "has_large_pad", lambda v: 1 if _clean_bool(v) else 0),
        ("large_pads", "large_pads", lambda v: _clean_int(v, 0, 100000)),
        ("medium_pads", "medium_pads", lambda v: _clean_int(v, 0, 100000)),
        ("small_pads", "small_pads", lambda v: _clean_int(v, 0, 100000)),
        (
            "distance_to_arrival",
            "distance_to_arrival",
            lambda v: _clean_float(v, 0.0, 10_000_000.0),
        ),
        ("is_planetary", "is_planetary", lambda v: 1 if _clean_bool(v) else 0),
        ("is_dssa_carrier", "is_dssa_carrier", lambda v: 1 if _clean_bool(v) else 0),
        ("carrier_name", "carrier_name", lambda v: _clean_text(v)),
        ("carrier_docking_access", "carrier_docking_access", lambda v: _clean_text(v, 32)),
        ("primary_economy", "primary_economy", lambda v: _clean_text(v, 64)),
        ("government", "government", lambda v: _clean_text(v, 64)),
        ("trending_24h", "trending_24h", _clean_float),
    )
    for source_key, column, cleaner in simple:
        if source_key in record:
            updates[column] = cleaner(record.get(source_key))
    for key in ("visits_6h", "visits_24h", "visits_7d", "visits_30d", "visits_all_time"):
        if key in record:
            updates[key] = _clean_int(record.get(key), 0, 10**15)
    if "prohibited_commodities" in record:
        keys = _clean_commodity_keys(record.get("prohibited_commodities"))
        updates["prohibited_commodities_json"] = (
            json.dumps(keys, separators=(",", ":")) if keys else None
        )
    if "services" in record:
        services = _clean_str_list(record.get("services"), max_items=100)
        updates["services_json"] = (
            json.dumps(services, ensure_ascii=False, separators=(",", ":")) if services else None
        )
    if "economies" in record:
        economies = _clean_str_list(record.get("economies"), max_items=20)
        updates["economies_json"] = (
            json.dumps(economies, ensure_ascii=False, separators=(",", ":")) if economies else None
        )
    if "controlling_minor_faction" in record:
        updates["controlling_minor_faction"] = _clean_text(
            record.get("controlling_minor_faction"), 128
        )
    if any(key in record for key in ("type", "carrier_name", "is_dssa_carrier")):
        type_ = updates.get("type", existing["type"])
        dssa = updates.get("is_dssa_carrier", existing["is_dssa_carrier"])
        carrier_name = updates.get("carrier_name", existing["carrier_name"])
        updates["is_player_owned"] = (
            1
            if (dssa or carrier_name or (type_ is not None and "carrier" in type_.casefold()))
            else 0
        )
    return updates


def apply_station_detail(
    conn: sqlite3.Connection,
    market_id: int,
    record: dict[str, Any],
    now: str,
) -> int:
    """Aplica detalle de estación (metadatos + mercado) con upsert por fecha.

    Devuelve el número de cotas escritas.
    """
    station = conn.execute(
        "SELECT * FROM stations WHERE market_id = ?", (market_id,)
    ).fetchone()
    if station is None:
        return 0
    updates = _detail_updates(record, station)
    rows = normalize_market_items(record.get("market"))
    quote_iso = to_iso_utc(record.get("market_updated_at"))
    if rows:
        if quote_iso is None:
            quote_iso = now
        updates["has_market_data"] = 1
    updates["source_updated_at"] = to_iso_utc(record.get("updated_at")) or station[
        "source_updated_at"
    ]
    assignments = ", ".join(f"{col} = ?" for col in updates)
    conn.execute(
        f"UPDATE stations SET {assignments}, synced_at = ? WHERE market_id = ?",
        [*updates.values(), now, market_id],
    )
    if not rows or quote_iso is None:
        return 0
    return upsert_market_rows(
        conn,
        market_id,
        rows,
        source="spansh",
        quote_updated_at=quote_iso,
        fetched_at=now,
    )


# ---------------------------------------------------------------------------
# Sincronización en segundo plano
# ---------------------------------------------------------------------------

_sync_lock = threading.Lock()
_sync_running = False
_sync_run_id: int | None = None


class SyncInProgressError(Exception):
    """Ya hay una sincronización en curso."""


def is_sync_running() -> bool:
    with _sync_lock:
        return _sync_running


def _empty_counts() -> dict[str, Any]:
    return {
        "stage": "starting",
        "systems_uc": 0,
        "stations_uc": 0,
        "stations_with_market": 0,
        "stations_with_market_data": 0,
        "market_quotes": 0,
        "extra_systems": 0,
        "skipped_stations": 0,
    }


def _write_progress(run_id: int, counts: dict[str, Any]) -> None:
    try:
        with connection() as conn, conn:
            conn.execute(
                "UPDATE sync_runs SET counts_json = ? WHERE id = ?",
                (json.dumps(counts, ensure_ascii=False, separators=(",", ":")), run_id),
            )
    except sqlite3.Error:
        logger.warning("No se pudo guardar el progreso de la sincronización %s", run_id)


def _finish_sync(
    run_id: int, status: str, counts: dict[str, Any], error: str | None
) -> None:
    try:
        with connection() as conn, conn:
            conn.execute(
                "UPDATE sync_runs SET status = ?, finished_at = ?, counts_json = ?, error = ?"
                " WHERE id = ?",
                (
                    status,
                    utc_now_iso(),
                    json.dumps(counts, ensure_ascii=False, separators=(",", ":")),
                    error,
                    run_id,
                ),
            )
    except sqlite3.Error:
        logger.exception("No se pudo finalizar la sincronización %s", run_id)


def recover_interrupted_syncs() -> int:
    """Marca como error sincronizaciones que quedaron 'running' tras un reinicio."""
    ensure_db()
    with connection() as conn, conn:
        cursor = conn.execute(
            "UPDATE sync_runs SET status = 'error', finished_at = ?, error = ?"
            " WHERE status = 'running'",
            (utc_now_iso(), "Sincronización interrumpida por reinicio del backend"),
        )
        return int(cursor.rowcount or 0)


def latest_sync_run() -> dict[str, Any] | None:
    ensure_db()
    with connection() as conn:
        row = conn.execute(
            "SELECT id, kind, status, started_at, finished_at, counts_json, error"
            " FROM sync_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    counts: dict[str, Any] = {}
    if row["counts_json"]:
        try:
            parsed = json.loads(row["counts_json"])
            if isinstance(parsed, dict):
                counts = parsed
        except ValueError:
            counts = {}
    return {
        "id": row["id"],
        "kind": row["kind"],
        "status": row["status"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "counts": counts,
        "error": row["error"],
    }


def sync_status() -> dict[str, Any]:
    running = is_sync_running()
    run = latest_sync_run()
    if run is not None and run["status"] == "running" and not running:
        recover_interrupted_syncs()
        run = latest_sync_run()
    return {"running": running, "last_run": run}


def start_sync(kind: str = "all") -> int:
    """Crea un sync_run y lanza la sincronización en un hilo daemon."""
    global _sync_running, _sync_run_id
    if kind not in {"all", "systems", "stations"}:
        raise ValueError("kind debe ser 'all', 'systems' o 'stations'")
    ensure_db()
    with _sync_lock:
        if _sync_running:
            raise SyncInProgressError("Ya hay una sincronización en curso")
        with connection() as conn, conn:
            conn.execute(
                "UPDATE sync_runs SET status = 'error', finished_at = ?, error = ?"
                " WHERE status = 'running'",
                (utc_now_iso(), "Sincronización interrumpida"),
            )
            cursor = conn.execute(
                "INSERT INTO sync_runs(kind, status, started_at, counts_json)"
                " VALUES (?, 'running', ?, ?)",
                (
                    kind,
                    utc_now_iso(),
                    json.dumps({"stage": "starting"}, separators=(",", ":")),
                ),
            )
            run_id = int(cursor.lastrowid or 0)
        _sync_running = True
        _sync_run_id = run_id
    thread = threading.Thread(
        target=_sync_worker, args=(run_id, kind), name=f"etp-sync-{run_id}", daemon=True
    )
    thread.start()
    return run_id


def _sync_worker(run_id: int, kind: str) -> None:
    global _sync_running, _sync_run_id
    counts = _empty_counts()

    def progress(**updates: Any) -> None:
        counts.update(updates)
        _write_progress(run_id, counts)

    try:
        with spansh.build_client() as client:
            _run_sync(client, kind, counts, progress)
        counts["stage"] = "completed"
        _finish_sync(run_id, "done", counts, None)
    except spansh.SpanshError as exc:
        logger.warning("Sincronización Spansh falló: %s", exc)
        counts["stage"] = "error"
        _finish_sync(run_id, "error", counts, str(exc) or "Error consultando Spansh")
    except Exception:
        logger.exception("Sincronización Spansh falló de forma inesperada")
        counts["stage"] = "error"
        _finish_sync(run_id, "error", counts, "Error interno durante la sincronización")
    finally:
        with _sync_lock:
            _sync_running = False
            _sync_run_id = None


def _has_uc_systems() -> bool:
    with connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM systems WHERE controlling_minor_faction = ? LIMIT 1",
            (UNION_COSMOS,),
        ).fetchone()
    return row is not None


def _run_sync(
    client: spansh.SpanshClient,
    kind: str,
    counts: dict[str, Any],
    progress: Callable[..., None],
) -> None:
    if kind in {"all", "systems"} or (kind == "stations" and not _has_uc_systems()):
        counts["systems_uc"] = _sync_systems(client, progress)
    if kind == "systems":
        return
    _sync_stations(client, counts, progress)


def _sync_systems(client: spansh.SpanshClient, progress: Callable[..., None]) -> int:
    total = 0
    pages = 0
    page = 0
    while page < MAX_SEARCH_PAGES:
        data = client.search_systems(faction=UNION_COSMOS, page=page, size=PAGE_SIZE)
        results = data.get("results")
        if not isinstance(results, list):
            raise spansh.SpanshError("Respuesta inválida de Spansh en systems/search")
        rows = [row for row in (normalize_system(item) for item in results) if row is not None]
        now = utc_now_iso()
        if rows:
            with connection() as conn, conn:
                for row in rows:
                    upsert_system(conn, row, now)
        total += len(rows)
        pages += 1
        progress(stage="systems", systems_uc=total, pages_systems=pages)
        if not results or len(results) < PAGE_SIZE:
            break
        declared = data.get("count")
        if isinstance(declared, int) and (page + 1) * PAGE_SIZE >= declared:
            break
        page += 1
    return total


def _process_station(
    conn: sqlite3.Connection,
    norm: dict[str, Any],
    rows: list[dict[str, Any]],
    quote_iso: str | None,
    system_needs_permit: bool,
    now: str,
    counters: dict[str, int],
) -> None:
    has_data = 1 if (rows and quote_iso) else 0
    norm["has_market_data"] = has_data
    _, final_has_data = upsert_station(
        conn, norm, now=now, system_needs_permit=system_needs_permit
    )
    if has_data and norm["market_id"] is not None and quote_iso is not None:
        counters["market_quotes"] += upsert_market_rows(
            conn,
            norm["market_id"],
            rows,
            source="spansh",
            quote_updated_at=quote_iso,
            fetched_at=now,
        )
    counters["stations_uc"] += 1
    if norm["has_market"]:
        counters["stations_with_market"] += 1
    if final_has_data:
        counters["stations_with_market_data"] += 1


def _page_complete(count: Any, results: list[Any], page: int) -> bool:
    if not results or len(results) < PAGE_SIZE:
        return True
    return isinstance(count, int) and (page + 1) * PAGE_SIZE >= count


def _sync_stations(
    client: spansh.SpanshClient,
    counts: dict[str, Any],
    progress: Callable[..., None],
) -> None:
    counters = {
        "stations_uc": 0,
        "stations_with_market": 0,
        "stations_with_market_data": 0,
        "market_quotes": 0,
        "extra_systems": 0,
        "skipped_stations": 0,
    }
    pending: dict[int, list[tuple[dict[str, Any], list[dict[str, Any]], str | None]]] = {}
    with connection() as conn:
        systems_meta = {
            row["id64"]: bool(row["needs_permit"])
            for row in conn.execute("SELECT id64, needs_permit FROM systems")
        }

    page = 0
    pages = 0
    while page < MAX_SEARCH_PAGES:
        data = client.search_stations(faction=UNION_COSMOS, page=page, size=PAGE_SIZE)
        results = data.get("results")
        if not isinstance(results, list):
            raise spansh.SpanshError("Respuesta inválida de Spansh en stations/search")
        now = utc_now_iso()
        ready: list[tuple[dict[str, Any], list[dict[str, Any]], str | None]] = []
        for raw in results:
            norm = normalize_station(raw)
            if norm is None:
                counters["skipped_stations"] += 1
                continue
            rows = normalize_market_items(raw.get("market"))
            quote_iso = norm["market_updated_at"]
            if rows and quote_iso is None:
                rows = []
            system_id = norm["system_id64"]
            if system_id in systems_meta:
                ready.append((norm, rows, quote_iso))
            else:
                pending.setdefault(system_id, []).append((norm, rows, quote_iso))
        if ready:
            with connection() as conn, conn:
                for norm, rows, quote_iso in ready:
                    _process_station(
                        conn,
                        norm,
                        rows,
                        quote_iso,
                        systems_meta[norm["system_id64"]],
                        now,
                        counters,
                    )
        pages += 1
        progress(
            stage="stations",
            pages_stations=pages,
            stations_uc=counters["stations_uc"],
            stations_with_market=counters["stations_with_market"],
            stations_with_market_data=counters["stations_with_market_data"],
            market_quotes=counters["market_quotes"],
            extra_systems=counters["extra_systems"],
            skipped_stations=counters["skipped_stations"],
        )
        if _page_complete(data.get("count"), results, page):
            break
        page += 1

    if not pending:
        counts.update(counters)
        return

    progress(
        stage="extra_systems",
        pending_systems=len(pending),
        extra_systems=counters["extra_systems"],
    )
    for system_id, items in pending.items():
        record: dict[str, Any] | None = None
        try:
            record = client.get_system(system_id)
        except spansh.SpanshError as exc:
            logger.warning("No se pudo obtener el sistema %s: %s", system_id, exc)
        sysrow = normalize_system(record) if record is not None else None
        if sysrow is None:
            counters["skipped_stations"] += len(items)
            logger.warning(
                "Sistema %s sin datos utilizables; %s estaciones omitidas",
                system_id,
                len(items),
            )
            continue
        now = utc_now_iso()
        permit = bool(sysrow["needs_permit"])
        with connection() as conn, conn:
            upsert_system(conn, sysrow, now)
            systems_meta[system_id] = permit
            for norm, rows, quote_iso in items:
                _process_station(conn, norm, rows, quote_iso, permit, now, counters)
        counters["extra_systems"] += 1
        progress(
            stage="extra_systems",
            stations_uc=counters["stations_uc"],
            stations_with_market=counters["stations_with_market"],
            stations_with_market_data=counters["stations_with_market_data"],
            market_quotes=counters["market_quotes"],
            extra_systems=counters["extra_systems"],
            skipped_stations=counters["skipped_stations"],
        )
    counts.update(counters)
