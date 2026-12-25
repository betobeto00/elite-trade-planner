"""Estado del comandante: aplicación de eventos EDMC/journal y lectura con antigüedad."""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from datetime import datetime
from typing import Any

from app.db import utc_now_iso
from app.services.freshness import age_since, parse_timestamp, to_iso_utc
from app.services.markets import apply_market_event, apply_market_summary

logger = logging.getLogger("etp.commander")

STALE_AFTER_SECONDS = 15 * 60
MAX_CREDITS = 10**15
MAX_CARGO = 1_000_000

SOURCE_RANK = {"edmc": 3, "journal": 2, "capi": 1, "manual": 0}

STATE_FIELDS = (
    "system_name",
    "system_id64",
    "station_name",
    "market_id",
    "x",
    "y",
    "z",
    "ship_type",
    "ship_id",
    "ship_name",
    "ship_ident",
    "max_jump_range",
    "fuel_main",
    "fuel_reserve",
    "fuel_capacity_main",
    "fuel_capacity_reserve",
    "cargo_capacity",
    "cargo_count",
    "credits",
    "docked",
    "on_foot",
)


def _clean_text(value: Any, max_len: int = 128) -> str | None:
    if not isinstance(value, str):
        return None
    text = "".join(ch for ch in value if ch >= " " and ch != "\x7f").strip()
    text = " ".join(text.split())
    return text[:max_len] or None


def _clean_int(value: Any, low: int | None = None, high: int | None = None) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        value = int(value)
    elif isinstance(value, str):
        try:
            value = int(value.strip())
        except ValueError:
            return None
    elif not isinstance(value, int):
        return None
    if low is not None and value < low:
        return None
    if high is not None and value > high:
        return None
    return value


def _clean_float(value: Any, low: float | None = None, high: float | None = None) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(number):
        return None
    if low is not None and number < low:
        return None
    if high is not None and number > high:
        return None
    return number


def _star_pos(entry: dict[str, Any]) -> tuple[float, float, float] | None:
    pos = entry.get("StarPos")
    if not isinstance(pos, (list, tuple)) or len(pos) != 3:
        return None
    values = [_clean_float(part, -1_000_000, 1_000_000) for part in pos]
    if any(part is None for part in values):
        return None
    return values[0], values[1], values[2]  # type: ignore[return-value]


def _fuel_capacity(updates: dict[str, Any], value: Any) -> None:
    if isinstance(value, dict):
        main = _clean_float(value.get("Main"), 0, 100_000)
        reserve = _clean_float(value.get("Reserve"), 0, 100_000)
        if main is not None:
            updates["fuel_capacity_main"] = main
        if reserve is not None:
            updates["fuel_capacity_reserve"] = reserve
    else:
        main = _clean_float(value, 0, 100_000)
        if main is not None:
            updates["fuel_capacity_main"] = main


def _apply_system_position(updates: dict[str, Any], entry: dict[str, Any]) -> None:
    system = _clean_text(entry.get("StarSystem"))
    if system:
        updates["system_name"] = system
    system_id = _clean_int(entry.get("SystemAddress"), 0, 10**20)
    if system_id is not None:
        updates["system_id64"] = system_id
    pos = _star_pos(entry)
    if pos is not None:
        updates["x"], updates["y"], updates["z"] = pos


def _apply_edmc_state(updates: dict[str, Any], state: Any) -> None:
    if not isinstance(state, dict):
        return
    ship = _clean_text(state.get("Ship"))
    if ship:
        updates["ship_type"] = ship.lower()
    ship_id = _clean_int(state.get("ShipID"), 0, 10**9)
    if ship_id is not None:
        updates["ship_id"] = ship_id
    fuel = state.get("Fuel")
    if isinstance(fuel, dict):
        main = _clean_float(fuel.get("FuelMain"), 0, 100_000)
        reserve = _clean_float(fuel.get("FuelReserve"), 0, 100_000)
        if main is not None:
            updates["fuel_main"] = main
        if reserve is not None:
            updates["fuel_reserve"] = reserve
    else:
        main = _clean_float(fuel, 0, 100_000)
        if main is not None:
            updates["fuel_main"] = main
    cargo = _clean_int(state.get("Cargo"), 0, MAX_CARGO)
    if cargo is not None:
        updates["cargo_count"] = cargo
    credits = _clean_int(state.get("Credits"), 0, MAX_CREDITS)
    if credits is not None:
        updates["credits"] = credits
    docked = state.get("Docked")
    if isinstance(docked, bool):
        updates["docked"] = docked
    on_foot = state.get("OnFoot")
    if isinstance(on_foot, bool):
        updates["on_foot"] = on_foot


def _apply_journal_entry(updates: dict[str, Any], entry: dict[str, Any]) -> tuple[str | None, str]:
    """Mapea un evento de journal (EDMC o archivo) a campos de commander_state."""
    etype = _clean_text(entry.get("event"), 64) or "Unknown"
    commander: str | None = None

    if etype == "Commander":
        commander = _clean_text(entry.get("Name"))
    elif etype == "LoadGame":
        commander = _clean_text(entry.get("Commander"))
        ship = _clean_text(entry.get("Ship"), 64)
        if ship:
            updates["ship_type"] = ship.lower()
        ship_id = _clean_int(entry.get("ShipID"), 0, 10**9)
        if ship_id is not None:
            updates["ship_id"] = ship_id
        if "ShipName" in entry:
            updates["ship_name"] = _clean_text(entry.get("ShipName")) or ""
        if "ShipIdent" in entry:
            updates["ship_ident"] = _clean_text(entry.get("ShipIdent")) or ""
        credits = _clean_int(entry.get("Credits"), 0, MAX_CREDITS)
        if credits is not None:
            updates["credits"] = credits
        fuel = _clean_float(entry.get("FuelLevel"), 0, 100_000)
        if fuel is not None:
            updates["fuel_main"] = fuel
        if "FuelCapacity" in entry:
            _fuel_capacity(updates, entry.get("FuelCapacity"))
    elif etype == "Loadout":
        ship = _clean_text(entry.get("Ship"), 64)
        if ship:
            updates["ship_type"] = ship.lower()
        ship_id = _clean_int(entry.get("ShipID"), 0, 10**9)
        if ship_id is not None:
            updates["ship_id"] = ship_id
        if "ShipName" in entry:
            updates["ship_name"] = _clean_text(entry.get("ShipName")) or ""
        if "ShipIdent" in entry:
            updates["ship_ident"] = _clean_text(entry.get("ShipIdent")) or ""
        cargo_capacity = _clean_int(entry.get("CargoCapacity"), 0, MAX_CARGO)
        if cargo_capacity is not None:
            updates["cargo_capacity"] = cargo_capacity
        max_jump = _clean_float(entry.get("MaxJumpRange"), 0, 10_000)
        if max_jump is not None:
            updates["max_jump_range"] = max_jump
        if "FuelCapacity" in entry:
            _fuel_capacity(updates, entry.get("FuelCapacity"))
    elif etype == "Location":
        _apply_system_position(updates, entry)
        is_docked = entry.get("Docked") is True
        updates["docked"] = is_docked
        if is_docked:
            station = _clean_text(entry.get("StationName"))
            if station:
                updates["station_name"] = station
            market_id = _clean_int(entry.get("MarketID"), 1)
            if market_id is not None:
                updates["market_id"] = market_id
        else:
            updates["station_name"] = None
            updates["market_id"] = None
    elif etype in ("FSDJump", "CarrierJump"):
        _apply_system_position(updates, entry)
        updates["docked"] = False
        updates["station_name"] = None
        updates["market_id"] = None
        updates["on_foot"] = False
        fuel = _clean_float(entry.get("FuelLevel"), 0, 100_000)
        if fuel is not None:
            updates["fuel_main"] = fuel
    elif etype == "Docked":
        _apply_system_position(updates, entry)
        station = _clean_text(entry.get("StationName"))
        if station:
            updates["station_name"] = station
        market_id = _clean_int(entry.get("MarketID"), 1)
        if market_id is not None:
            updates["market_id"] = market_id
        updates["docked"] = True
    elif etype == "Undocked":
        updates["docked"] = False
        updates["station_name"] = None
        updates["market_id"] = None
    elif etype == "Cargo":
        count = _clean_int(entry.get("Count"), 0, MAX_CARGO)
        if count is not None:
            updates["cargo_count"] = count
    elif etype in ("MarketBuy", "MarketSell"):
        credits = _clean_int(entry.get("Credits"), 0, MAX_CREDITS)
        if credits is not None:
            updates["credits"] = credits
        cargo = _clean_int(entry.get("Cargo"), 0, MAX_CARGO)
        if cargo is not None:
            updates["cargo_count"] = cargo
    elif etype == "ShipyardSwap":
        ship = _clean_text(entry.get("ShipType"), 64)
        if ship:
            updates["ship_type"] = ship.lower()
        ship_id = _clean_int(entry.get("ShipID"), 0, 10**9)
        if ship_id is not None:
            updates["ship_id"] = ship_id
        if "ShipName" in entry:
            updates["ship_name"] = _clean_text(entry.get("ShipName")) or ""
        if "ShipIdent" in entry:
            updates["ship_ident"] = _clean_text(entry.get("ShipIdent")) or ""
    elif etype == "Embark":
        updates["on_foot"] = False
    elif etype == "Disembark":
        updates["on_foot"] = True
    return commander, etype


def _apply_dashboard_entry(updates: dict[str, Any], entry: dict[str, Any]) -> None:
    flags = _clean_int(entry.get("Flags"), 0, 2**32 - 1)
    if flags is not None:
        updates["docked"] = bool(flags & 1)
    fuel = entry.get("Fuel")
    if isinstance(fuel, dict):
        main = _clean_float(fuel.get("FuelMain"), 0, 100_000)
    else:
        main = _clean_float(fuel, 0, 100_000)
    if main is not None:
        updates["fuel_main"] = main
    cargo = _clean_int(entry.get("Cargo"), 0, MAX_CARGO)
    if cargo is not None:
        updates["cargo_count"] = cargo
    on_foot = entry.get("OnFoot")
    if isinstance(on_foot, bool):
        updates["on_foot"] = on_foot


def _apply_cmdr_summary(updates: dict[str, Any], summary: dict[str, Any]) -> str | None:
    commander = _clean_text(summary.get("commander"))
    credits = _clean_int(summary.get("credits"), 0, MAX_CREDITS)
    if credits is not None:
        updates["credits"] = credits
    ship = summary.get("ship")
    if isinstance(ship, str):
        clean_ship = _clean_text(ship, 64)
        if clean_ship:
            updates["ship_type"] = clean_ship.lower()
    elif isinstance(ship, dict):
        clean_ship = _clean_text(ship.get("type") or ship.get("name"), 64)
        if clean_ship:
            updates["ship_type"] = clean_ship.lower()
        ship_id = _clean_int(ship.get("id"), 0, 10**9)
        if ship_id is not None:
            updates["ship_id"] = ship_id
        if "name" in ship:
            updates["ship_name"] = _clean_text(ship.get("name")) or ""
        if "ident" in ship:
            updates["ship_ident"] = _clean_text(ship.get("ident")) or ""
    docked = summary.get("docked")
    if isinstance(docked, bool):
        updates["docked"] = docked
    on_foot = summary.get("on_foot")
    if isinstance(on_foot, bool):
        updates["on_foot"] = on_foot
    system = summary.get("system")
    if isinstance(system, str):
        clean_system = _clean_text(system)
        if clean_system:
            updates["system_name"] = clean_system
    elif isinstance(system, dict):
        clean_system = _clean_text(system.get("name"))
        if clean_system:
            updates["system_name"] = clean_system
        system_id = _clean_int(system.get("id64"), 0, 10**20)
        if system_id is not None:
            updates["system_id64"] = system_id
    station = summary.get("station")
    if isinstance(station, str):
        clean_station = _clean_text(station)
        if clean_station:
            updates["station_name"] = clean_station
    elif isinstance(station, dict):
        clean_station = _clean_text(station.get("name"))
        if clean_station:
            updates["station_name"] = clean_station
        market_id = _clean_int(station.get("market_id"), 1)
        if market_id is not None:
            updates["market_id"] = market_id
    for field, low, high, kind in (
        ("cargo_capacity", 0, MAX_CARGO, "int"),
        ("cargo_count", 0, MAX_CARGO, "int"),
        ("max_jump_range", 0, 10_000, "float"),
    ):
        raw = summary.get(field)
        if kind == "int":
            value = _clean_int(raw, low, high)
            if value is not None:
                updates[field] = value
        else:
            number = _clean_float(raw, low, high)
            if number is not None:
                updates[field] = number
    return commander


def _build_updates(
    kind: str,
    event_type: str | None,
    entry: dict[str, Any] | None,
    summary: dict[str, Any] | None,
    state: dict[str, Any] | None,
) -> tuple[str | None, dict[str, Any], str]:
    updates: dict[str, Any] = {}
    commander: str | None = None
    etype = _clean_text(event_type, 64) or "Unknown"

    if kind == "journal" and entry is not None:
        _apply_edmc_state(updates, state)
        entry_commander, etype = _apply_journal_entry(updates, entry)
        if entry_commander:
            commander = entry_commander
    elif kind == "dashboard" and entry is not None:
        _apply_dashboard_entry(updates, entry)
        etype = _clean_text(event_type, 64) or "Status"
    elif kind == "cmdr_data" and summary is not None:
        commander = _apply_cmdr_summary(updates, summary)
        etype = _clean_text(event_type, 64) or "CmdrData"
    return commander, updates, etype


def _safe_apply_markets(
    conn: sqlite3.Connection,
    *,
    kind: str,
    event_type: str | None,
    entry: dict[str, Any] | None,
    summary: dict[str, Any] | None,
    source: str,
    timestamp: str,
    received_at: str,
) -> None:
    try:
        if kind == "journal" and entry is not None:
            etype = entry.get("event") if isinstance(entry.get("event"), str) else event_type
            if etype == "Market":
                apply_market_event(
                    conn,
                    entry,
                    source="edmc" if source == "journal" else source,
                    event_timestamp=timestamp,
                    fetched_at=received_at,
                )
        elif kind == "cmdr_data" and summary is not None:
            market = summary.get("market")
            if isinstance(market, dict):
                apply_market_summary(
                    conn,
                    market,
                    source="edmc" if source == "journal" else source,
                    default_timestamp=timestamp,
                    fetched_at=received_at,
                )
    except sqlite3.Error:
        raise
    except Exception:
        logger.warning("No se pudo aplicar el mercado del evento (%s)", event_type or kind)


def apply_event(
    conn: sqlite3.Connection,
    *,
    commander: str | None,
    source: str,
    kind: str,
    event_type: str | None = None,
    entry: Any = None,
    summary: Any = None,
    state: Any = None,
    event_timestamp: Any = None,
    received_at: str | None = None,
) -> bool:
    """Aplica un evento ya aceptado sobre `markets` y `commander_state` dentro de la transacción.

    Precedencia: mayor timestamp gana; en empate, `edmc` > `journal` > `capi` > `manual`.
    Nunca borra campos con valores ausentes (solo limpia estación/sistema cuando el evento lo dice).
    """
    received = received_at or utc_now_iso()
    timestamp = to_iso_utc(event_timestamp) or received
    entry_dict = entry if isinstance(entry, dict) else None
    summary_dict = summary if isinstance(summary, dict) else None
    state_dict = state if isinstance(state, dict) else None

    _safe_apply_markets(
        conn,
        kind=kind,
        event_type=event_type,
        entry=entry_dict,
        summary=summary_dict,
        source=source,
        timestamp=timestamp,
        received_at=received,
    )

    resolved_commander, updates, etype = _build_updates(
        kind, event_type, entry_dict, summary_dict, state_dict
    )
    name = _clean_text(commander) or resolved_commander
    if not name or not updates:
        return False

    raw_json = json.dumps(
        {"event": etype, "updates": updates},
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )[:4000]
    existing = conn.execute(
        "SELECT * FROM commander_state WHERE commander = ?", (name,)
    ).fetchone()
    if existing is not None:
        new_dt = parse_timestamp(timestamp)
        old_dt = parse_timestamp(existing["event_timestamp"])
        if new_dt is not None and old_dt is not None:
            if new_dt < old_dt:
                return False
            if new_dt == old_dt and SOURCE_RANK.get(source, 0) < SOURCE_RANK.get(
                existing["source"], 0
            ):
                return False
        merged = {field: existing[field] for field in STATE_FIELDS}
        merged.update(updates)
        assignments = ", ".join(f"{field} = ?" for field in STATE_FIELDS)
        conn.execute(
            f"UPDATE commander_state SET {assignments}, event_timestamp = ?, source = ?,"
            " received_at = ?, raw_json = ? WHERE commander = ?",
            (
                *[merged[field] for field in STATE_FIELDS],
                timestamp,
                source,
                received,
                raw_json,
                name,
            ),
        )
    else:
        values = [updates.get(field) for field in STATE_FIELDS]
        columns = ", ".join(STATE_FIELDS)
        placeholders = ", ".join("?" for _ in STATE_FIELDS)
        conn.execute(
            f"INSERT INTO commander_state (commander, {columns}, event_timestamp, source,"
            f" received_at, raw_json) VALUES (?, {placeholders}, ?, ?, ?, ?)",
            (name, *values, timestamp, source, received, raw_json),
        )
    return True


def get_commander_state(
    conn: sqlite3.Connection, now: datetime | str | None = None
) -> dict[str, Any] | None:
    """Estado actual con `is_stale`, `age_minutes` y etiqueta; None si no hay datos."""
    row = conn.execute(
        "SELECT * FROM commander_state"
        " ORDER BY received_at DESC, event_timestamp DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    event_timestamp = row["event_timestamp"]
    age = age_since(event_timestamp, now)
    age_seconds = age.total_seconds() if age is not None else None
    is_stale = age_seconds is None or age_seconds > STALE_AFTER_SECONDS
    age_minutes = None if age_seconds is None else max(0, int(age_seconds // 60))

    system = None
    if row["system_name"] is not None or row["system_id64"] is not None:
        system = {
            "id64": row["system_id64"],
            "name": row["system_name"],
            "x": row["x"],
            "y": row["y"],
            "z": row["z"],
        }
    station = None
    if row["station_name"] is not None or row["market_id"] is not None:
        station = {"name": row["station_name"], "market_id": row["market_id"]}

    def _optional_bool(value: Any) -> bool | None:
        return None if value is None else bool(value)

    return {
        "commander": row["commander"],
        "system": system,
        "station": station,
        "docked": _optional_bool(row["docked"]),
        "on_foot": _optional_bool(row["on_foot"]),
        "ship": {
            "type": row["ship_type"],
            "id": row["ship_id"],
            "name": row["ship_name"],
            "ident": row["ship_ident"],
        },
        "max_jump_range": row["max_jump_range"],
        "fuel": {
            "main": row["fuel_main"],
            "reserve": row["fuel_reserve"],
            "capacity_main": row["fuel_capacity_main"],
            "capacity_reserve": row["fuel_capacity_reserve"],
        },
        "cargo": {"capacity": row["cargo_capacity"], "count": row["cargo_count"]},
        "credits": row["credits"],
        "event_timestamp": event_timestamp,
        "source": row["source"],
        "received_at": row["received_at"],
        "is_stale": is_stale,
        "age_minutes": age_minutes,
        "label": "Última sesión conocida" if is_stale else "En vivo",
    }


def _sim_int(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (low <= value <= high):
        raise ValueError(f"{name} debe ser un entero entre {low} y {high}")
    return value


def _sim_number(value: Any, name: str, low: float, high: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not (low <= float(value) <= high)
    ):
        raise ValueError(f"{name} debe ser un número entre {low} y {high}")
    return float(value)


def validate_simulation_overrides(packet: Any) -> dict[str, Any]:
    """Valida overrides de simulación aceptados (lista blanca)."""
    if not isinstance(packet, dict):
        raise ValueError("El cuerpo debe ser un objeto JSON")
    allowed = {"credits", "cargo_capacity", "cargo_count", "max_jump_range"}
    unknown = set(packet) - allowed
    if unknown:
        raise ValueError(
            f"Campo de simulación no permitido: {', '.join(sorted(unknown))}"
        )
    clean: dict[str, Any] = {}
    if "credits" in packet:
        clean["credits"] = _sim_int(packet["credits"], "credits", 0, 10**12)
    if "cargo_capacity" in packet:
        clean["cargo_capacity"] = _sim_int(packet["cargo_capacity"], "cargo_capacity", 1, 100_000)
    if "cargo_count" in packet:
        clean["cargo_count"] = _sim_int(packet["cargo_count"], "cargo_count", 0, 100_000)
    if "max_jump_range" in packet:
        clean["max_jump_range"] = _sim_number(
            packet["max_jump_range"], "max_jump_range", 0.1, 10_000.0
        )
    return clean


def get_simulation_overrides(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT value_json FROM app_settings WHERE key = 'simulation_overrides'"
    ).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row["value_json"])
    except ValueError:
        return None
    if not isinstance(data, dict) or not data:
        return None
    return data


def set_simulation_overrides(conn: sqlite3.Connection, overrides: dict[str, Any]) -> None:
    if not overrides:
        clear_simulation_overrides(conn)
        return
    conn.execute(
        "INSERT INTO app_settings(key, value_json, updated_at)"
        " VALUES ('simulation_overrides', ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json,"
        " updated_at = excluded.updated_at",
        (json.dumps(overrides, ensure_ascii=False, separators=(",", ":")), utc_now_iso()),
    )


def clear_simulation_overrides(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM app_settings WHERE key = 'simulation_overrides'")
