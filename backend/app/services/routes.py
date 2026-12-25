"""Planificador local de loops sobre mercados cacheados en SQLite (sin /trade/* de Spansh)."""

from __future__ import annotations

import logging
import math
import threading
import time
from datetime import timedelta
from typing import Any

from app.config import load_config
from app.db import connection, ensure_db
from app.errors import ApiError
from app.schemas import EndpointUnit, LoopsRequest
from app.services import jobs
from app.services import stations as stations_service
from app.services.commander import get_commander_state, get_simulation_overrides
from app.services.danger import max_danger
from app.services.freshness import age_since, worst_freshness
from app.sources import spansh

logger = logging.getLogger("etp.routes")

JOB_KIND = "local_loops"
PLANNER_MAX_FETCHES = 10
MAX_GRAPH_STATIONS = 500
MAX_TOP_EDGES = 12
MAX_OPPORTUNITIES_PER_EDGE = 5
MAX_LOOP_EVALUATIONS = 100000
MAX_LOOP_SECONDS = 25.0


def _bad(message: str) -> ApiError:
    return ApiError(400, "INVALID_REQUEST", message)


def _bool_or(value: bool | None, default: Any) -> bool:
    return bool(default) if value is None else bool(value)


def _station_ref(row: Any) -> dict[str, Any]:
    return {
        "market_id": row["market_id"],
        "station_name": row["name"],
        "system": row["system_name"],
    }


def _point_distance(origin: dict[str, Any], x: Any, y: Any, z: Any) -> float | None:
    values = (origin.get("x"), origin.get("y"), origin.get("z"), x, y, z)
    if any(
        not isinstance(value, (int, float)) or isinstance(value, bool) for value in values
    ):
        return None
    if not all(math.isfinite(float(value)) for value in values):
        return None
    return math.dist(
        (float(origin["x"]), float(origin["y"]), float(origin["z"])),
        (float(x), float(y), float(z)),
    )


def _jumps(distance_ly: float, max_hop_distance_ly: float) -> int:
    if distance_ly <= 0:
        return 0
    return max(1, int(math.ceil(distance_ly / max_hop_distance_ly - 1e-9)))


def _find_unit_station(conn: Any, unit: EndpointUnit) -> Any | None:
    if unit.market_id is not None:
        return stations_service.get_station_row(conn, unit.market_id)
    if unit.system_name and unit.station_name:
        return stations_service.find_station_by_system_name(
            conn, unit.system_name, unit.station_name
        )
    return None


def _find_unit_system(conn: Any, unit: EndpointUnit) -> Any | None:
    if unit.system_id64 is not None:
        return conn.execute(
            "SELECT id64, name, x, y, z FROM systems WHERE id64 = ?", (unit.system_id64,)
        ).fetchone()
    if unit.system_name:
        return conn.execute(
            "SELECT id64, name, x, y, z FROM systems WHERE name = ? COLLATE NOCASE"
            " ORDER BY id64 LIMIT 1",
            (unit.system_name[:128],),
        ).fetchone()
    return None


def _station_rejection_reasons(row: Any, effective: dict[str, Any]) -> list[str]:
    """Motivos por los que una estación no cumple los filtros del planificador."""
    reasons: list[str] = []
    if row["controlling_minor_faction"] != stations_service.UNION_COSMOS:
        reasons.append("no pertenece a Union Cosmos")
    if row["market_id"] is None:
        reasons.append("sin market_id")
    if not row["has_market_data"]:
        reasons.append("sin datos de mercado")
    if effective["requires_large_pad"] and not row["has_large_pad"]:
        reasons.append("sin pad grande")
    if not effective["allow_planetary"] and row["is_planetary"]:
        reasons.append("estación planetaria no permitida")
    if not effective["allow_player_owned"] and row["is_player_owned"]:
        reasons.append("portaaviones de jugador no permitido")
    if (
        effective["allow_player_owned"]
        and not effective["allow_restricted_access"]
        and row["is_player_owned"]
        and row["carrier_docking_access"] not in (None, "All")
    ):
        reasons.append("acceso restringido no permitido")
    if not effective["allow_permit_systems"] and (
        row["requires_permit"] or row["system_needs_permit"]
    ):
        reasons.append("requiere permiso")
    max_arrival = effective["max_distance_to_arrival_ls"]
    if max_arrival is not None and (
        row["distance_to_arrival"] is None or row["distance_to_arrival"] > max_arrival
    ):
        reasons.append("distancia de llegada fuera del límite")
    freshness = stations_service.station_market_freshness(row)
    age_limit = effective["max_price_age_days"]
    status = freshness["status"]
    if status == "unknown":
        if not (effective["include_unknown_freshness"] and age_limit is None):
            reasons.append("frescura desconocida")
    elif age_limit is not None and (freshness["age_days"] or 0) > age_limit:
        reasons.append("frescura supera max_price_age_days")
    danger = stations_service.station_danger(row)
    max_danger_value = effective["max_danger"]
    if max_danger_value is not None and (
        danger["unknown"] or danger["score"] is None or danger["score"] > max_danger_value
    ):
        reasons.append("peligro supera max_danger")
    return reasons


def _station_rank_key(row: Any) -> tuple[Any, ...]:
    freshness = stations_service.station_market_freshness(row)
    unknown = 1 if freshness["status"] == "unknown" else 0
    age = freshness["age_days"] if freshness["age_days"] is not None else math.inf
    visits = row["visits_30d"] if row["visits_30d"] is not None else -1
    return (unknown, age, -visits, (row["name"] or "").casefold(), row["market_id"] or 0)


def _summarize_reasons(reasons_count: dict[str, int]) -> str:
    return ", ".join(f"{reason} ({count})" for reason, count in sorted(reasons_count.items()))


def _resolve_origin(
    conn: Any, unit: EndpointUnit, effective: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    if unit.type == "station":
        row = _find_unit_station(conn, unit)
        if row is None:
            raise _bad(
                "La estación origen no existe en la base sincronizada. Sincroniza Spansh"
                " o revisa market_id/sistema+estación."
            )
        reasons = _station_rejection_reasons(row, effective)
        if reasons:
            raise _bad(
                f"La estación origen {row['name']} no cumple los filtros: "
                + "; ".join(reasons)
                + "."
            )
        description = {
            "type": "station",
            **_station_ref(row),
            "system_id64": row["system_id64"],
        }
        return description, {
            "x": row["system_x"],
            "y": row["system_y"],
            "z": row["system_z"],
        }

    system = _find_unit_system(conn, unit)
    if system is None:
        raise _bad(f"Sistema origen no encontrado: {unit.system_id64 or unit.system_name}")
    rows = stations_service.stations_in_system(conn, system["id64"])
    if not rows:
        raise _bad(
            f"El sistema origen {system['name']} no tiene estaciones Union Cosmos con mercado."
        )
    passing: list[Any] = []
    reasons_count: dict[str, int] = {}
    for row in rows:
        reasons = _station_rejection_reasons(row, effective)
        if reasons:
            for reason in reasons:
                reasons_count[reason] = reasons_count.get(reason, 0) + 1
        else:
            passing.append(row)
    if not passing:
        raise _bad(
            f"El sistema origen {system['name']} tiene {len(rows)} estaciones UC con mercado,"
            f" pero ninguna cumple los filtros: {_summarize_reasons(reasons_count)}."
        )
    passing.sort(key=_station_rank_key)
    chosen = passing[: effective["max_candidates"]]
    description = {
        "type": "system",
        "system_id64": system["id64"],
        "system_name": system["name"],
        "stations": [_station_ref(row) for row in chosen],
    }
    return description, {"x": system["x"], "y": system["y"], "z": system["z"]}


def _resolve_destination(
    conn: Any,
    unit: EndpointUnit,
    effective: dict[str, Any],
    origin_coords: dict[str, Any],
) -> dict[str, Any]:
    radius = effective["search_radius_ly"]
    if unit.type == "station":
        row = _find_unit_station(conn, unit)
        if row is None:
            raise _bad(
                "La estación destino no existe en la base sincronizada. Sincroniza Spansh"
                " o revisa market_id/sistema+estación."
            )
        reasons = _station_rejection_reasons(row, effective)
        if reasons:
            raise _bad(
                f"La estación destino {row['name']} no cumple los filtros: "
                + "; ".join(reasons)
                + "."
            )
        distance = _point_distance(
            origin_coords, row["system_x"], row["system_y"], row["system_z"]
        )
        if distance is None or distance > radius:
            shown = f"{distance:.1f} ly" if distance is not None else "desconocida"
            raise _bad(
                f"El destino {row['name']} está fuera del radio de búsqueda"
                f" ({shown} > {radius} ly). Aumenta search_radius_ly."
            )
        return {
            "type": "station",
            **_station_ref(row),
            "system_id64": row["system_id64"],
        }

    system = _find_unit_system(conn, unit)
    if system is None:
        raise _bad(f"Sistema destino no encontrado: {unit.system_id64 or unit.system_name}")
    rows = stations_service.stations_in_system(conn, system["id64"])
    if not rows:
        raise _bad(
            f"El sistema destino {system['name']} no tiene estaciones Union Cosmos con mercado."
        )
    passing: list[Any] = []
    reasons_count: dict[str, int] = {}
    for row in rows:
        reasons = _station_rejection_reasons(row, effective)
        distance = _point_distance(
            origin_coords, row["system_x"], row["system_y"], row["system_z"]
        )
        if distance is None or distance > radius:
            reasons.append("fuera del radio de búsqueda")
        if reasons:
            for reason in reasons:
                reasons_count[reason] = reasons_count.get(reason, 0) + 1
        else:
            passing.append(row)
    if not passing:
        raise _bad(
            f"El sistema destino {system['name']} tiene {len(rows)} estaciones UC con mercado,"
            f" pero ninguna cumple los filtros: {_summarize_reasons(reasons_count)}."
        )
    passing.sort(key=_station_rank_key)
    chosen = passing[: effective["max_candidates"]]
    return {
        "type": "system",
        "system_id64": system["id64"],
        "system_name": system["name"],
        "stations": [_station_ref(row) for row in chosen],
    }


def prepare_loops_request(req: LoopsRequest) -> dict[str, Any]:
    """Valida la solicitud, resuelve valores efectivos y extremos; devuelve params del job."""
    cfg = load_config()
    fields_set = req.model_fields_set
    ensure_db()
    with connection() as conn:
        state = get_commander_state(conn)
        overrides = get_simulation_overrides(conn) if req.simulation else None
        missing: list[str] = []

        if req.cargo_capacity is not None:
            cargo = req.cargo_capacity
        elif overrides and overrides.get("cargo_capacity") is not None:
            cargo = overrides["cargo_capacity"]
        elif (
            state
            and isinstance(state.get("cargo"), dict)
            and state["cargo"].get("capacity") is not None
        ):
            cargo = state["cargo"]["capacity"]
        else:
            cargo = None
            missing.append("cargo_capacity")

        if req.credits is not None:
            credits = req.credits
        elif overrides and overrides.get("credits") is not None:
            credits = overrides["credits"]
        elif state and state.get("credits") is not None:
            credits = state["credits"]
        else:
            credits = None
            missing.append("credits")

        if req.max_hop_distance_ly is not None:
            max_hop = req.max_hop_distance_ly
        elif overrides and overrides.get("max_jump_range") is not None:
            max_hop = overrides["max_jump_range"]
        elif state and state.get("max_jump_range") is not None:
            max_hop = state["max_jump_range"]
        else:
            max_hop = None
            missing.append("max_hop_distance_ly")

        if missing:
            raise _bad(
                "Faltan datos de la nave ("
                + ", ".join(missing)
                + "). Indica esos campos en la solicitud o abre EDMC/juego"
                " para actualizar el estado."
            )
        if not isinstance(cargo, int) or isinstance(cargo, bool) or not (1 <= cargo <= 100000):
            raise _bad("'cargo_capacity' debe ser un entero entre 1 y 100000")
        if not isinstance(credits, int) or isinstance(credits, bool) or credits < 0:
            raise _bad("'credits' debe ser un entero >= 0")
        max_hop_value = float(max_hop)
        if not math.isfinite(max_hop_value) or not (0 < max_hop_value <= 10000):
            raise _bad("'max_hop_distance_ly' debe ser un número > 0 y <= 10000")

        effective: dict[str, Any] = {
            "origin": None,
            "destination": None,
            "search_radius_ly": float(
                cfg["search_radius_ly"]
                if req.search_radius_ly is None
                else req.search_radius_ly
            ),
            "max_hop_distance_ly": max_hop_value,
            "cargo_capacity": int(cargo),
            "credits": int(credits),
            "max_price_age_days": (
                req.max_price_age_days
                if "max_price_age_days" in fields_set
                else cfg["max_price_age_days"]
            ),
            "include_unknown_freshness": bool(req.include_unknown_freshness),
            "requires_large_pad": _bool_or(
                req.requires_large_pad, cfg["requires_large_pad"]
            ),
            "allow_planetary": _bool_or(req.allow_planetary, cfg["allow_planetary"]),
            "allow_player_owned": _bool_or(
                req.allow_player_owned, cfg["allow_player_owned"]
            ),
            "allow_restricted_access": _bool_or(
                req.allow_restricted_access, cfg["allow_restricted_access"]
            ),
            "allow_permit_systems": _bool_or(
                req.allow_permit_systems, cfg["allow_permit_systems"]
            ),
            "allow_prohibited": _bool_or(
                req.allow_prohibited, cfg["allow_prohibited"]
            ),
            "max_distance_to_arrival_ls": (
                req.max_distance_to_arrival_ls
                if "max_distance_to_arrival_ls" in fields_set
                else cfg["max_distance_to_arrival_ls"]
            ),
            "min_supply": int(cfg["min_supply"] if req.min_supply is None else req.min_supply),
            "min_demand": int(cfg["min_demand"] if req.min_demand is None else req.min_demand),
            "max_danger": (
                req.max_danger if "max_danger" in fields_set else cfg["max_danger"]
            ),
            "loop_size": int(cfg["loop_size"] if req.loop_size is None else req.loop_size),
            "top": int(cfg["top"] if req.top is None else req.top),
            "max_candidates": int(
                cfg["max_candidates"] if req.max_candidates is None else req.max_candidates
            ),
            "simulation": bool(req.simulation),
            "source": "local",
        }

        origin_desc, origin_coords = _resolve_origin(conn, req.origin, effective)
        effective["origin"] = origin_desc
        if req.destination is not None:
            effective["destination"] = _resolve_destination(
                conn, req.destination, effective, origin_coords
            )

    request_dict = req.model_dump(mode="json", exclude_unset=True)
    return {"request": request_dict, "effective": effective}


# ---------------------------------------------------------------------------
# Job local: carga de mercados, grafo de tramos y búsqueda de loops
# ---------------------------------------------------------------------------


def _chunks(values: list[int], size: int = 500) -> list[list[int]]:
    return [values[i : i + size] for i in range(0, len(values), size)]


def _cache_stats(conn: Any, mids: list[int]) -> dict[int, dict[str, Any]]:
    stats: dict[int, dict[str, Any]] = {}
    for chunk in _chunks(mids):
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT market_id, COUNT(*) AS n, MAX(fetched_at) AS fetched_at"
            f" FROM markets WHERE market_id IN ({placeholders}) GROUP BY market_id",
            chunk,
        ).fetchall()
        for row in rows:
            stats[row["market_id"]] = {"rows": row["n"], "fetched_at": row["fetched_at"]}
    return stats


def _load_market_quotes(conn: Any, mids: list[int]) -> dict[int, list[Any]]:
    quotes: dict[int, list[Any]] = {}
    for chunk in _chunks(mids):
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT market_id, commodity, buy_price, sell_price, supply, demand"
            f" FROM markets WHERE market_id IN ({placeholders})",
            chunk,
        ).fetchall()
        for row in rows:
            quotes.setdefault(row["market_id"], []).append(row)
    return quotes


def _endpoint_mids(description: dict[str, Any] | None) -> list[int]:
    if not description:
        return []
    if description.get("type") == "station":
        market_id = description.get("market_id")
        return [int(market_id)] if market_id is not None else []
    return [
        int(station["market_id"])
        for station in description.get("stations", [])
        if station.get("market_id") is not None
    ]


def _suggestions(effective: dict[str, Any]) -> list[str]:
    suggestions: list[str] = []
    if effective["max_price_age_days"] is not None:
        suggestions.append(
            f"Aumenta max_price_age_days (actual {effective['max_price_age_days']} días)"
            " o usa null para incluir datos antiguos/obsoletos."
        )
    suggestions.append("Aumenta max_hop_distance_ly o reduce loop_size.")
    suggestions.append("Amplía search_radius_ly si hay estaciones fuera del radio actual.")
    if effective["requires_large_pad"]:
        suggestions.append("Desactiva requires_large_pad para incluir estaciones sin pad grande.")
    if not effective["allow_planetary"]:
        suggestions.append("Activa allow_planetary para incluir estaciones planetarias.")
    if not effective["allow_player_owned"]:
        suggestions.append(
            "Activa allow_player_owned (y allow_restricted_access) para incluir portaaviones."
        )
    if not effective["allow_permit_systems"]:
        suggestions.append("Activa allow_permit_systems para incluir sistemas con permiso.")
    if not effective["allow_prohibited"]:
        suggestions.append(
            "Activa allow_prohibited para permitir vender commodities prohibidas en destino."
        )
    if effective["max_danger"] is not None:
        suggestions.append("Aumenta o quita max_danger.")
    if effective["max_distance_to_arrival_ls"] is not None:
        suggestions.append("Aumenta o quita max_distance_to_arrival_ls.")
    if effective["min_supply"] > 1 or effective["min_demand"] > 1:
        suggestions.append("Reduce min_supply/min_demand.")
    if effective["destination"] is not None:
        suggestions.append("Prueba sin destination para buscar cualquier loop de vuelta al origen.")
    return suggestions


def _build_station_data(
    row: Any,
    quotes: list[Any],
    commodity_names: dict[str, str],
    effective: dict[str, Any],
    origin_coords: dict[str, Any],
    distance_origin: float,
) -> dict[str, Any]:
    min_supply = effective["min_supply"]
    min_demand = effective["min_demand"]
    buys: dict[str, dict[str, Any]] = {}
    sells: dict[str, dict[str, Any]] = {}
    for quote in quotes:
        key = quote["commodity"]
        buy_price = quote["buy_price"]
        sell_price = quote["sell_price"]
        supply = quote["supply"]
        demand = quote["demand"]
        name = commodity_names.get(key) or key
        if (
            isinstance(buy_price, int)
            and buy_price > 0
            and isinstance(supply, int)
            and supply >= min_supply
        ):
            buys[key] = {"buy_price": buy_price, "supply": supply, "display_name": name}
        if (
            isinstance(sell_price, int)
            and sell_price > 0
            and isinstance(demand, int)
            and demand >= min_demand
        ):
            sells[key] = {
                "sell_price": sell_price,
                "demand": demand,
                "display_name": name,
            }
    summary = stations_service.station_summary(row, origin_coords)
    return {
        "mid": row["market_id"],
        "row": row,
        "summary": summary,
        "freshness": summary["freshness"],
        "danger": summary["danger"],
        "ref": _station_ref(row),
        "coords": (float(row["system_x"]), float(row["system_y"]), float(row["system_z"])),
        "buys": buys,
        "sells": sells,
        "prohibited": set(stations_service.station_prohibited_keys(row)),
        "distance_origin": round(distance_origin, 2),
    }


def _build_edges(
    universe: dict[int, dict[str, Any]],
    effective: dict[str, Any],
    progress: jobs.ProgressCallback,
    cancel_event: threading.Event,
) -> tuple[dict[int, list[dict[str, Any]]], dict[tuple[int, int], dict[str, Any]]]:
    cargo = effective["cargo_capacity"]
    allow_prohibited = effective["allow_prohibited"]
    max_hop = effective["max_hop_distance_ly"]
    mids = list(universe.keys())
    adjacency: dict[int, list[dict[str, Any]]] = {}
    edge_index: dict[tuple[int, int], dict[str, Any]] = {}
    for index, from_mid in enumerate(mids):
        if cancel_event.is_set():
            raise jobs.JobCancelled()
        if index % 25 == 0:
            progress(
                {
                    "stage": "building_edges",
                    "stations_done": index,
                    "stations_total": len(mids),
                    "edges": len(edge_index),
                }
            )
        source = universe[from_mid]
        edges: list[dict[str, Any]] = []
        for to_mid in mids:
            if to_mid == from_mid:
                continue
            target = universe[to_mid]
            distance = math.dist(source["coords"], target["coords"])
            if distance > max_hop:
                continue
            opportunities: list[dict[str, Any]] = []
            skipped: list[str] = []
            for commodity, buy in source["buys"].items():
                sell = target["sells"].get(commodity)
                if sell is None or sell["sell_price"] <= buy["buy_price"]:
                    continue
                if not allow_prohibited and commodity in target["prohibited"]:
                    if len(skipped) < 3 and commodity not in skipped:
                        skipped.append(commodity)
                    continue
                tons_capacity = min(cargo, buy["supply"], sell["demand"])
                if tons_capacity <= 0:
                    continue
                profit_per_ton = sell["sell_price"] - buy["buy_price"]
                opportunities.append(
                    {
                        "commodity": commodity,
                        "display_name": buy["display_name"] or sell["display_name"] or commodity,
                        "buy_price": buy["buy_price"],
                        "sell_price": sell["sell_price"],
                        "supply": buy["supply"],
                        "demand": sell["demand"],
                        "profit_per_ton": profit_per_ton,
                        "estimate": tons_capacity * profit_per_ton,
                    }
                )
            if not opportunities:
                continue
            opportunities.sort(
                key=lambda item: (
                    -item["estimate"],
                    -item["profit_per_ton"],
                    item["commodity"],
                )
            )
            opportunities = opportunities[:MAX_OPPORTUNITIES_PER_EDGE]
            edges.append(
                {
                    "from": from_mid,
                    "to": to_mid,
                    "distance_ly": distance,
                    "jumps": _jumps(distance, max_hop),
                    "opportunities": opportunities,
                    "skipped_prohibited": skipped,
                    "best_estimate": opportunities[0]["estimate"],
                }
            )
        edges.sort(key=lambda item: (-item["best_estimate"], item["to"]))
        edges = edges[:MAX_TOP_EDGES]
        adjacency[from_mid] = edges
        for edge in edges:
            edge_index[(from_mid, edge["to"])] = edge
    progress(
        {
            "stage": "building_edges",
            "stations_done": len(mids),
            "stations_total": len(mids),
            "edges": len(edge_index),
        }
    )
    return adjacency, edge_index


def _simulate_loop(
    sequence: list[int],
    edge_index: dict[tuple[int, int], dict[str, Any]],
    universe: dict[int, dict[str, Any]],
    effective: dict[str, Any],
    stale_mids: set[int],
    destination_set: set[int] | None,
) -> dict[str, Any] | None:
    """Simula un loop con caja secuencial y devuelve el resultado o None si no es viable."""
    cargo = effective["cargo_capacity"]
    min_supply = effective["min_supply"]
    min_demand = effective["min_demand"]
    cash = effective["credits"]
    cumulative_profit = 0
    peak = 0
    hops: list[dict[str, Any]] = []
    total_profit = 0
    total_distance = 0.0
    total_jumps = 0
    loop_warnings: list[str] = []
    length = len(sequence)

    for index in range(length):
        from_mid = sequence[index]
        to_mid = sequence[(index + 1) % length]
        edge = edge_index.get((from_mid, to_mid))
        if edge is None:
            return None
        best: tuple[tuple[int, int], dict[str, Any], int] | None = None
        for opportunity in edge["opportunities"]:
            buy_price = opportunity["buy_price"]
            sell_price = opportunity["sell_price"]
            if buy_price <= 0 or sell_price <= buy_price:
                continue
            if opportunity["supply"] < min_supply or opportunity["demand"] < min_demand:
                continue
            tons = min(
                cargo,
                opportunity["supply"],
                opportunity["demand"],
                cash // buy_price,
            )
            if tons <= 0:
                continue
            profit_per_ton = sell_price - buy_price
            profit = tons * profit_per_ton
            key = (profit, profit_per_ton)
            if best is None or key > best[0]:
                best = (key, opportunity, tons)
        if best is None:
            return None
        _, opportunity, tons = best
        buy_price = opportunity["buy_price"]
        sell_price = opportunity["sell_price"]
        profit_per_ton = opportunity["profit_per_ton"]
        profit_total = tons * profit_per_ton
        capital_needed = buy_price * tons
        peak = max(peak, capital_needed - cumulative_profit)
        cash = cash - capital_needed + tons * sell_price
        cumulative_profit += profit_total
        total_profit += profit_total
        total_distance += edge["distance_ly"]
        total_jumps += edge["jumps"]

        source = universe[from_mid]
        target = universe[to_mid]
        hops.append(
            {
                "from": {
                    **source["ref"],
                    "freshness": source["freshness"],
                    "danger": source["danger"],
                },
                "to": {
                    **target["ref"],
                    "freshness": target["freshness"],
                    "danger": target["danger"],
                },
                "commodity": opportunity["commodity"],
                "display_name": opportunity["display_name"],
                "buy_price": buy_price,
                "sell_price": sell_price,
                "supply": opportunity["supply"],
                "demand": opportunity["demand"],
                "tons": tons,
                "capital_needed": capital_needed,
                "profit_per_ton": profit_per_ton,
                "profit_total": profit_total,
                "distance_ly": round(edge["distance_ly"], 2),
                "jumps": edge["jumps"],
                "freshness": worst_freshness([source["freshness"], target["freshness"]]),
                "danger": max_danger([source["danger"], target["danger"]]),
            }
        )
        for skipped in edge.get("skipped_prohibited", []):
            message = f"Commodity prohibida en destino omitida: {skipped}"
            if message not in loop_warnings:
                loop_warnings.append(message)
        if from_mid in stale_mids or to_mid in stale_mids:
            message = "Datos de caché vencida en alguna parada (sin refrescar en este job)."
            if message not in loop_warnings:
                loop_warnings.append(message)

    if peak < 0:
        peak = 0
    worst = worst_freshness([hop["freshness"] for hop in hops])
    danger = max_danger([hop["danger"] for hop in hops])
    if worst["status"] == "unknown":
        loop_warnings.append(
            "Alguna parada no tiene fecha de actualización (frescura desconocida)."
        )
    if danger["unknown"]:
        loop_warnings.append("Algún sistema no tiene datos de seguridad (peligro desconocido).")

    origin_ref = universe[sequence[0]]["ref"]
    if destination_set is not None:
        destination_ref = next(
            (universe[mid]["ref"] for mid in sequence[1:] if mid in destination_set),
            origin_ref,
        )
    else:
        destination_ref = universe[sequence[-1]]["ref"] if length > 1 else origin_ref
    return {
        "id": "",
        "mode": "loops",
        "origin": origin_ref,
        "destination": destination_ref,
        "stops": [universe[mid]["ref"] for mid in sequence],
        "hops": hops,
        "totals": {
            "profit_total": total_profit,
            "capital_needed": peak,
            "hops": len(hops),
            "jumps": total_jumps,
            "distance_ly": round(total_distance, 2),
            "worst_freshness": worst,
            "max_danger": danger,
        },
        "source": "local",
        "warnings": loop_warnings,
    }


def _loop_sort_key(loop: dict[str, Any]) -> tuple[Any, ...]:
    totals = loop["totals"]
    sequence = tuple(hop["from"]["market_id"] for hop in loop["hops"])
    return (
        -totals["profit_total"],
        totals["capital_needed"],
        totals["jumps"],
        totals["distance_ly"],
        sequence,
    )


def plan_loops(
    params: dict[str, Any],
    progress: jobs.ProgressCallback,
    cancel_event: threading.Event,
) -> dict[str, Any]:
    """Ejecuta un job de loops: mercados cacheados, grafo acotado y búsqueda de ciclos."""
    effective = params.get("effective") or {}
    origin_desc = effective.get("origin") or {}
    destination_desc = effective.get("destination")
    anchor_mids = _endpoint_mids(origin_desc)
    destination_mids = _endpoint_mids(destination_desc)
    destination_set: set[int] | None = (
        set(destination_mids) if destination_desc is not None else None
    )
    if not anchor_mids:
        raise jobs.JobError(
            "INVALID_REQUEST", "El extremo origen no tiene estaciones resueltas."
        )

    progress({"stage": "resolving"})
    ensure_db()
    cfg = load_config()
    ttl_hours = float(cfg["market_cache_ttl_hours"])
    warnings: list[str] = []

    with connection() as conn:
        all_rows = stations_service.planner_station_rows(conn)
    rows_by_mid = {row["market_id"]: row for row in all_rows}
    for mid in [*anchor_mids, *destination_mids]:
        if mid not in rows_by_mid:
            raise jobs.JobError(
                "INVALID_REQUEST",
                f"La estación {mid} no tiene datos de mercado disponibles en la base.",
            )
    required_mids = set(anchor_mids) | set(destination_mids)
    first_anchor = rows_by_mid[anchor_mids[0]]
    origin_coords = {
        "x": first_anchor["system_x"],
        "y": first_anchor["system_y"],
        "z": first_anchor["system_z"],
    }
    radius = effective["search_radius_ly"]
    candidates: list[tuple[Any, float]] = []
    for row in all_rows:
        mid = row["market_id"]
        if mid is None:
            continue
        distance = _point_distance(
            origin_coords, row["system_x"], row["system_y"], row["system_z"]
        )
        if distance is None or distance > radius:
            continue
        if _station_rejection_reasons(row, effective):
            continue
        candidates.append((row, distance))

    for mid in required_mids:
        if not any(row["market_id"] == mid for row, _ in candidates):
            name = rows_by_mid[mid]["name"]
            raise jobs.JobError(
                "INVALID_REQUEST",
                f"La estación {name} ya no cumple los filtros o está fuera del radio.",
            )

    total_candidates = len(candidates)
    if total_candidates > MAX_GRAPH_STATIONS:
        candidates.sort(key=lambda pair: _station_rank_key(pair[0]))
        chosen: list[tuple[Any, float]] = []
        chosen_mids: set[int] = set()
        for pair in candidates:
            if pair[0]["market_id"] in required_mids and len(chosen) < MAX_GRAPH_STATIONS:
                chosen.append(pair)
                chosen_mids.add(pair[0]["market_id"])
        for pair in candidates:
            if len(chosen) >= MAX_GRAPH_STATIONS:
                break
            if pair[0]["market_id"] not in chosen_mids:
                chosen.append(pair)
                chosen_mids.add(pair[0]["market_id"])
        candidates = chosen
        warnings.append(
            f"Se analizaron {len(candidates)} de {total_candidates} estaciones candidatas"
            " dentro del radio (límite de búsqueda)."
        )

    candidate_mids = [row["market_id"] for row, _ in candidates]
    progress(
        {
            "stage": "markets",
            "candidates": len(candidate_mids),
            "markets_total": len(candidate_mids),
            "markets_done": 0,
            "markets_fetched": 0,
            "markets_failed": 0,
            "markets_cached": 0,
        }
    )

    with connection() as conn:
        stats = _cache_stats(conn, candidate_mids)

    priority_order = anchor_mids + [mid for mid in destination_mids if mid not in anchor_mids]
    priority_rank = {mid: index for index, mid in enumerate(priority_order)}
    needs_refresh: list[tuple[int, int]] = []
    fresh_cache_count = 0
    for mid in candidate_mids:
        stat = stats.get(mid)
        if stat is None or not stat.get("rows"):
            needs_refresh.append((priority_rank.get(mid, 1000), mid))
            continue
        age = age_since(stat.get("fetched_at"))
        if age is None or age > timedelta(hours=ttl_hours):
            needs_refresh.append((priority_rank.get(mid, 1000), mid))
        else:
            fresh_cache_count += 1
    needs_refresh.sort(key=lambda item: item[0])
    to_fetch = [mid for _, mid in needs_refresh[:PLANNER_MAX_FETCHES]]
    deferred = len(needs_refresh) - len(to_fetch)
    markets_fetched = 0
    markets_failed = 0
    for index, mid in enumerate(to_fetch):
        if cancel_event.is_set():
            raise jobs.JobCancelled()
        try:
            stations_service.refresh_station_market(mid)
            markets_fetched += 1
        except stations_service.RefreshBusyError:
            markets_failed += 1
        except spansh.SpanshError as exc:
            markets_failed += 1
            logger.info("No se pudo refrescar el mercado %s: %s", mid, exc)
        progress(
            {
                "stage": "markets",
                "markets_done": index + 1,
                "markets_fetched": markets_fetched,
                "markets_failed": markets_failed,
                "markets_cached": fresh_cache_count,
            }
        )
    if deferred > 0:
        warnings.append(
            f"Se omitió el refresco automático de {deferred} estaciones"
            f" (límite {PLANNER_MAX_FETCHES} por job); se usó la caché disponible."
        )
    if markets_failed:
        warnings.append(
            f"No se pudo refrescar el mercado de {markets_failed} estaciones;"
            " se usó la caché disponible cuando existía."
        )

    with connection() as conn:
        stats_after = _cache_stats(conn, candidate_mids)
        quotes_by_mid = _load_market_quotes(conn, candidate_mids)
        commodity_names = {
            row["commodity_key"]: row["display_name"]
            for row in conn.execute("SELECT commodity_key, display_name FROM commodities")
        }

    universe: dict[int, dict[str, Any]] = {}
    stale_mids: set[int] = set()
    dropped_no_data = 0
    for row, distance in candidates:
        mid = row["market_id"]
        quotes = quotes_by_mid.get(mid) or []
        if not quotes:
            if mid in required_mids:
                raise jobs.JobError(
                    "INVALID_REQUEST",
                    f"La estación {row['name']} no tiene datos de mercado disponibles.",
                )
            dropped_no_data += 1
            continue
        stat = stats_after.get(mid)
        age = age_since(stat.get("fetched_at")) if stat else None
        if age is None or age > timedelta(hours=ttl_hours):
            stale_mids.add(mid)
        universe[mid] = _build_station_data(
            row, quotes, commodity_names, effective, origin_coords, distance
        )
    if dropped_no_data:
        warnings.append(
            f"{dropped_no_data} estaciones candidatas sin datos de mercado fueron excluidas."
        )
    for mid in required_mids:
        if mid not in universe:
            raise jobs.JobError(
                "INVALID_REQUEST",
                f"La estación {rows_by_mid[mid]['name']} no tiene datos de mercado disponibles.",
            )

    adjacency, edge_index = _build_edges(universe, effective, progress, cancel_event)

    loop_size = effective["loop_size"]
    top = effective["top"]
    anchors = [mid for mid in anchor_mids if mid in universe]
    best_loops: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    loops_found = 0
    evaluations = 0
    truncated = False
    timed_out = False
    start_search = time.monotonic()
    progress(
        {
            "stage": "searching",
            "candidates": len(universe),
            "edges": len(edge_index),
            "anchors_total": len(anchors),
            "anchors_done": 0,
            "evaluated": 0,
            "loops_found": 0,
        }
    )

    def record_loop(sequence: list[int]) -> None:
        nonlocal loops_found
        loop = _simulate_loop(
            sequence, edge_index, universe, effective, stale_mids, destination_set
        )
        if loop is None:
            return
        loops_found += 1
        key = _loop_sort_key(loop)
        if len(best_loops) < top:
            best_loops.append((key, loop))
            best_loops.sort(key=lambda item: item[0])
        elif key < best_loops[-1][0]:
            best_loops[-1] = (key, loop)
            best_loops.sort(key=lambda item: item[0])

    def dfs(
        current: int,
        dest_hit: bool,
        anchor: int,
        sequence: list[int],
        visited: set[int],
    ) -> None:
        nonlocal evaluations, truncated, timed_out
        if truncated or timed_out:
            return
        depth = len(sequence)
        if depth == loop_size:
            if edge_index.get((current, anchor)) is None:
                return
            if destination_set is not None and not dest_hit:
                return
            evaluations += 1
            if evaluations > MAX_LOOP_EVALUATIONS:
                truncated = True
                return
            if evaluations % 256 == 0:
                if cancel_event.is_set():
                    raise jobs.JobCancelled()
                if time.monotonic() - start_search > MAX_LOOP_SECONDS:
                    timed_out = True
                    return
            record_loop(list(sequence))
            return
        remaining_after = (loop_size - 1) - depth
        for edge in adjacency.get(current, []):
            nxt = edge["to"]
            if nxt in visited:
                continue
            nxt_hit = dest_hit or (
                destination_set is not None and nxt in destination_set
            )
            if destination_set is not None and not nxt_hit and remaining_after == 0:
                continue
            visited.add(nxt)
            sequence.append(nxt)
            dfs(nxt, nxt_hit, anchor, sequence, visited)
            sequence.pop()
            visited.remove(nxt)
            if truncated or timed_out:
                return

    for anchor_index, anchor in enumerate(anchors):
        if cancel_event.is_set():
            raise jobs.JobCancelled()
        visited = {anchor}
        sequence = [anchor]
        initial_hit = destination_set is not None and anchor in destination_set
        dfs(anchor, initial_hit, anchor, sequence, visited)
        progress(
            {
                "stage": "searching",
                "candidates": len(universe),
                "edges": len(edge_index),
                "anchors_total": len(anchors),
                "anchors_done": anchor_index + 1,
                "evaluated": evaluations,
                "loops_found": loops_found,
            }
        )

    if truncated:
        warnings.append(
            "Búsqueda truncada por límite de evaluaciones; reduce loop_size o afina filtros."
        )
    if timed_out:
        warnings.append(
            "Búsqueda truncada por tiempo máximo; reduce loop_size, radio o filtros."
        )

    results: list[dict[str, Any]] = []
    for index, (_, loop) in enumerate(best_loops, start=1):
        loop["id"] = f"loop-{index}"
        results.append(loop)

    reasons: list[str] = []
    suggestions: list[str] = []
    if not results:
        if len(universe) < 2:
            reasons.append(
                "No hay suficientes estaciones UC con mercado y filtros válidos dentro del"
                " radio para formar un loop."
            )
        elif not edge_index:
            reasons.append(
                "No hay tramos rentables entre estaciones candidatas dentro de"
                f" max_hop_distance_ly ({effective['max_hop_distance_ly']} ly)"
                " y los filtros activos."
            )
        else:
            reasons.append(
                f"No se encontraron ciclos rentables de {loop_size} paradas con los filtros"
                f" y el destino indicados (se evaluaron {evaluations} combinaciones)."
            )
        if destination_set is not None:
            reasons.append(
                "El ciclo debe pasar por una estación del destino; prueba sin destination"
                " o con loop_size mayor."
            )
        cheapest_buy = min(
            (
                buy["buy_price"]
                for station in universe.values()
                for buy in station["buys"].values()
            ),
            default=None,
        )
        if cheapest_buy is not None and effective["credits"] < cheapest_buy:
            reasons.append(
                "Los créditos disponibles no permiten comprar ni una tonelada en las"
                " estaciones candidatas."
            )
        suggestions = _suggestions(effective)

    if effective["max_price_age_days"] is None:
        warnings.append("Sin límite de antigüedad: se incluyen datos antiguos y obsoletos.")
    elif effective["max_price_age_days"] > 90:
        warnings.append("Límite de antigüedad mayor de 90 días: se incluyen datos obsoletos.")
    if (
        effective["include_unknown_freshness"]
        and effective["max_price_age_days"] is not None
    ):
        warnings.append(
            "Las estaciones sin fecha de actualización no se incluyen cuando hay un"
            " límite de antigüedad."
        )
    if stale_mids:
        warnings.append(
            f"{len(stale_mids)} estaciones usan datos de caché vencida"
            f" (TTL {ttl_hours} h) sin refrescar en este job."
        )
    warnings.append(
        "Los saltos son una estimación euclídea (ceil(distancia / max_hop_distance_ly)),"
        " no una ruta exacta."
    )

    result = {
        "count": len(results),
        "results": results,
        "warnings": warnings,
        "reasons": reasons,
        "suggestions": suggestions,
        "stats": {
            "candidates": len(universe),
            "candidates_total": total_candidates,
            "edges": len(edge_index),
            "evaluations": evaluations,
            "loops_found": loops_found,
            "anchors": len(anchors),
            "markets_total": len(candidate_mids),
            "markets_cached": fresh_cache_count,
            "markets_fetched": markets_fetched,
            "markets_failed": markets_failed,
            "markets_deferred": deferred,
            "markets_stale_cache": len(stale_mids),
        },
    }
    progress(
        {
            "stage": "completed",
            "candidates": len(universe),
            "edges": len(edge_index),
            "evaluated": evaluations,
            "loops_found": loops_found,
        }
    )
    return result


jobs.register_handler(JOB_KIND, plan_loops)
