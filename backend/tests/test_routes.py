"""Tests de Fase 4: planificador local de loops, filtros, mercados y jobs (sin red)."""

from __future__ import annotations

import threading
import time
from typing import Any

from app.db import connection, ensure_db
from app.services import jobs
from tests.conftest import iso_ago

S1 = 2001
S2 = 2002
S3 = 2003
ALPHA = 1001
BETA = 1002
GAMMA = 1003


def add_system(
    conn: Any,
    id64: int,
    name: str,
    x: float,
    y: float,
    z: float,
    *,
    security: str | None = "High",
    faction: str = "Union Cosmos",
    needs_permit: int = 0,
    faction_state: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO systems(id64, name, x, y, z, security, government, primary_economy,"
        " state, controlling_minor_faction, controlling_minor_faction_state, needs_permit,"
        " synced_at) VALUES (?, ?, ?, ?, ?, ?, 'Democracy', 'Industrial', NULL, ?, ?, ?, ?)",
        (id64, name, x, y, z, security, faction, faction_state, needs_permit, iso_ago(days=1)),
    )


def add_station(
    conn: Any,
    market_id: int,
    system_id64: int,
    name: str,
    *,
    faction: str = "Union Cosmos",
    type_: str | None = "Orbis Starport",
    updated_at: str | None = None,
    prohibited: list[str] | None = None,
    is_planetary: int = 0,
    has_large_pad: int = 1,
    distance_to_arrival: float | None = 100.0,
    is_player_owned: int = 0,
    carrier_name: str | None = None,
    carrier_docking_access: str | None = None,
    requires_permit: int = 0,
    visits_30d: int | None = 10,
) -> None:
    updated = updated_at or iso_ago(minutes=5)
    conn.execute(
        "INSERT INTO stations(station_key, market_id, system_id64, name, type,"
        " controlling_minor_faction, government, has_market, has_market_data, has_large_pad,"
        " distance_to_arrival, is_planetary, is_player_owned, is_dssa_carrier, carrier_name,"
        " carrier_docking_access, requires_permit, prohibited_commodities_json, visits_30d,"
        " market_updated_at, market_updated_source, synced_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'Democracy', 1, 1, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?,"
        " 'spansh', ?)",
        (
            f"spansh:{market_id}",
            market_id,
            system_id64,
            name,
            type_,
            faction,
            has_large_pad,
            distance_to_arrival,
            is_planetary,
            is_player_owned,
            carrier_name,
            carrier_docking_access,
            requires_permit,
            ("[" + ",".join(f'"{item}"' for item in prohibited) + "]")
            if prohibited
            else None,
            visits_30d,
            updated,
            iso_ago(minutes=5),
        ),
    )


def add_quote(
    conn: Any,
    market_id: int,
    commodity: str,
    *,
    buy_price: int = 0,
    sell_price: int = 0,
    supply: int = 0,
    demand: int = 0,
    fetched_at: str | None = None,
    quote_updated_at: str | None = None,
) -> None:
    fetched = fetched_at or iso_ago(minutes=5)
    quoted = quote_updated_at or fetched
    conn.execute(
        "INSERT OR IGNORE INTO commodities(commodity_key, display_name, category, updated_at)"
        " VALUES (?, ?, 'Trade', ?)",
        (commodity, commodity.replace("_", " ").title(), quoted),
    )
    conn.execute(
        "INSERT INTO markets(market_id, commodity, buy_price, sell_price, supply, demand,"
        " category, quote_updated_at, source, fetched_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 'Trade', ?, 'spansh', ?)",
        (market_id, commodity, buy_price, sell_price, supply, demand, quoted, fetched),
    )


def seed_base() -> None:
    ensure_db()
    now = iso_ago(minutes=5)
    with connection() as conn, conn:
        add_system(conn, S1, "Origin", 0.0, 0.0, 0.0)
        add_system(conn, S2, "Near", 10.0, 0.0, 0.0)
        add_system(conn, S3, "LowSec", 30.0, 0.0, 0.0, security="Low")
        add_station(conn, ALPHA, S1, "Alpha One", updated_at=now)
        add_quote(conn, ALPHA, "gold", buy_price=1000, supply=100)
        add_quote(conn, ALPHA, "silver", sell_price=900, demand=100)
        add_quote(conn, ALPHA, "tea", buy_price=600, supply=100, sell_price=600, demand=100)
        add_station(conn, BETA, S2, "Beta One", updated_at=now)
        add_quote(conn, BETA, "gold", sell_price=2000, demand=100)
        add_quote(conn, BETA, "silver", buy_price=500, supply=100)
        add_station(conn, GAMMA, S3, "Gamma One", updated_at=now)
        add_quote(conn, GAMMA, "silver", sell_price=1500, demand=100)
        add_quote(conn, GAMMA, "tea", buy_price=200, supply=100)


def base_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "origin": {"type": "station", "market_id": ALPHA},
        "destination": None,
        "cargo_capacity": 8,
        "credits": 10000,
        "max_hop_distance_ly": 53.5,
        "loop_size": 2,
        "top": 5,
    }
    payload.update(overrides)
    return payload


def start_loops(client: Any, payload: dict[str, Any]) -> str:
    resp = client.post("/api/routes/loops", json=payload)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "queued"
    assert body["mode"] == "loops"
    assert isinstance(body["job_id"], str) and len(body["job_id"]) == 32
    return body["job_id"]


def wait_job(client: Any, job_id: str, timeout: float = 8.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    body: dict[str, Any] = {}
    while time.monotonic() < deadline:
        body = client.get(f"/api/routes/jobs/{job_id}").json()
        if body["status"] in ("done", "error", "cancelled"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"El job no terminó a tiempo: {body}")


def run_loops(client: Any, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = start_loops(client, payload)
    job = wait_job(client, job_id)
    assert job["status"] == "done", job
    assert job["error"] is None
    return job


def test_reserved_modes_return_501(client):
    for path in ("/api/routes/route", "/api/routes/enroute"):
        resp = client.post(path, json={"origin": {"type": "system", "system_id64": S1}})
        assert resp.status_code == 501
        body = resp.json()
        assert body["error"]["code"] == "NOT_IMPLEMENTED"
        assert "MVP" in body["error"]["message"]
    assert client.post("/api/routes/route").status_code == 501


def test_basic_two_stop_loop(client):
    seed_base()
    job = run_loops(client, base_payload())
    assert job["mode"] == "loops"
    assert job["request"]["origin"] == {"type": "station", "market_id": ALPHA}
    effective = job["effective"]
    assert effective["origin"]["station_name"] == "Alpha One"
    assert effective["origin"]["system"] == "Origin"
    assert effective["source"] == "local"
    assert effective["cargo_capacity"] == 8
    assert effective["credits"] == 10000
    assert effective["loop_size"] == 2
    assert job["progress"]["stage"] == "completed"
    assert job["progress"]["poll_count"] >= 1

    result = job["result"]
    assert result["count"] == 1
    assert result["warnings"]
    loop = result["results"][0]
    assert loop["id"] == "loop-1"
    assert loop["mode"] == "loops"
    assert loop["source"] == "local"
    assert loop["origin"] == {"market_id": ALPHA, "station_name": "Alpha One", "system": "Origin"}
    assert loop["destination"] == {"market_id": BETA, "station_name": "Beta One", "system": "Near"}
    assert len(loop["stops"]) == 2
    assert loop["totals"]["profit_total"] == 11200
    assert loop["totals"]["capital_needed"] == 8000
    assert loop["totals"]["hops"] == 2
    assert loop["totals"]["jumps"] == 2
    assert loop["totals"]["distance_ly"] == 20.0
    assert loop["totals"]["worst_freshness"]["status"] == "fresh"
    assert loop["totals"]["max_danger"]["score"] == 0
    assert len(loop["hops"]) == 2

    first, second = loop["hops"]
    assert first["from"]["market_id"] == ALPHA
    assert first["to"]["market_id"] == BETA
    assert first["commodity"] == "gold"
    assert first["display_name"] == "Gold"
    assert first["buy_price"] == 1000
    assert first["sell_price"] == 2000
    assert first["supply"] == 100
    assert first["demand"] == 100
    assert first["tons"] == 8
    assert first["capital_needed"] == 8000
    assert first["profit_per_ton"] == 1000
    assert first["profit_total"] == 8000
    assert first["distance_ly"] == 10.0
    assert first["jumps"] == 1
    assert first["freshness"]["status"] == "fresh"
    assert first["danger"]["score"] == 0
    assert first["from"]["freshness"]["status"] == "fresh"
    assert first["to"]["danger"]["score"] == 0
    assert second["from"]["market_id"] == BETA
    assert second["to"]["market_id"] == ALPHA
    assert second["commodity"] == "silver"
    assert second["buy_price"] == 500
    assert second["sell_price"] == 900
    assert second["tons"] == 8
    assert second["profit_per_ton"] == 400
    assert second["profit_total"] == 3200
    assert second["capital_needed"] == 4000


def test_three_stop_loop_and_destination_constraint(client):
    seed_base()
    job = run_loops(client, base_payload(loop_size=3))
    result = job["result"]
    assert result["count"] == 1
    loop = result["results"][0]
    stops = [stop["market_id"] for stop in loop["stops"]]
    assert stops == [ALPHA, BETA, GAMMA]
    assert loop["origin"]["market_id"] == ALPHA
    assert loop["destination"]["market_id"] == GAMMA
    assert [hop["commodity"] for hop in loop["hops"]] == ["gold", "silver", "tea"]
    assert loop["totals"]["profit_total"] == 19200
    assert loop["totals"]["capital_needed"] == 8000
    assert loop["totals"]["hops"] == 3
    assert loop["totals"]["jumps"] == 3
    assert loop["totals"]["distance_ly"] == 60.0
    assert loop["totals"]["max_danger"]["score"] == 30
    assert loop["totals"]["max_danger"]["label"] == "Medio"
    assert loop["totals"]["max_danger"]["unknown"] is False

    with_dest = run_loops(
        client,
        base_payload(
            loop_size=3,
            destination={"type": "station", "market_id": BETA},
        ),
    )
    assert with_dest["effective"]["destination"]["station_name"] == "Beta One"
    loop = with_dest["result"]["results"][0]
    assert [stop["market_id"] for stop in loop["stops"]] == [ALPHA, BETA, GAMMA]
    assert loop["destination"]["market_id"] == BETA

    no_loop = run_loops(
        client,
        base_payload(loop_size=2, destination={"type": "station", "market_id": GAMMA}),
    )
    result = no_loop["result"]
    assert result["count"] == 0
    assert result["results"] == []
    assert result["reasons"]
    assert any("destino" in reason for reason in result["reasons"])
    assert result["suggestions"]


def test_four_endpoint_combinations(client):
    seed_base()
    combos = [
        (
            {"type": "station", "market_id": ALPHA},
            {"type": "station", "market_id": BETA},
        ),
        (
            {"type": "station", "market_id": ALPHA},
            {"type": "system", "system_id64": S2},
        ),
        (
            {"type": "system", "system_id64": S1},
            {"type": "station", "market_id": BETA},
        ),
        (
            {"type": "system", "system_id64": S1},
            {"type": "system", "system_id64": S2},
        ),
    ]
    for origin, destination in combos:
        job = run_loops(client, base_payload(origin=origin, destination=destination))
        result = job["result"]
        assert result["count"] == 1, (origin, destination)
        loop = result["results"][0]
        assert loop["origin"]["market_id"] == ALPHA
        assert loop["destination"]["market_id"] == BETA
        assert loop["totals"]["profit_total"] == 11200
        destination_effective = job["effective"]["destination"]
        if destination["type"] == "system":
            assert destination_effective["system_id64"] == S2
            assert destination_effective["stations"][0]["market_id"] == BETA
        else:
            assert destination_effective["market_id"] == BETA
    # Origen por nombre de sistema y destino por nombre de estación.
    by_names = run_loops(
        client,
        base_payload(
            origin={"type": "system", "system_name": "origin"},
            destination={
                "type": "station",
                "system_name": "near",
                "station_name": "Beta One",
            },
        ),
    )
    assert by_names["result"]["results"][0]["stops"][0]["market_id"] == ALPHA


def test_credits_and_cargo_simulation(client):
    seed_base()
    # Créditos 3000: primer tramo limitado a 3 t; el resto a bodega completa.
    job = run_loops(client, base_payload(loop_size=3, credits=3000))
    loop = job["result"]["results"][0]
    hops = loop["hops"]
    assert [hop["tons"] for hop in hops] == [3, 8, 8]
    assert [hop["profit_total"] for hop in hops] == [3000, 8000, 3200]
    assert hops[0]["capital_needed"] == 3000
    assert loop["totals"]["profit_total"] == 14200
    assert loop["totals"]["capital_needed"] == 3000

    # Bodega 2 t y créditos de sobra: pico de capital 2000.
    small = run_loops(client, base_payload(loop_size=3, cargo_capacity=2, credits=100000))
    loop = small["result"]["results"][0]
    assert [hop["tons"] for hop in loop["hops"]] == [2, 2, 2]
    assert loop["totals"]["profit_total"] == 4800
    assert loop["totals"]["capital_needed"] == 2000

    # Créditos 0: sin resultados y motivo explícito.
    broke = run_loops(client, base_payload(credits=0))
    assert broke["result"]["count"] == 0
    assert any("créditos" in reason for reason in broke["result"]["reasons"])


def test_price_age_and_old_data(client, spansh_mock):
    seed_base()
    with connection() as conn, conn:
        add_station(
            conn,
            1013,
            S2,
            "Old Port",
            updated_at=iso_ago(days=100),
        )
        old = iso_ago(days=100)
        add_quote(conn, 1013, "gold", sell_price=3000, demand=100, quote_updated_at=old)
        add_quote(conn, 1013, "silver", buy_price=100, supply=100, quote_updated_at=old)
    default = run_loops(client, base_payload())
    assert default["result"]["results"][0]["destination"]["market_id"] == BETA

    allowed = run_loops(client, base_payload(max_price_age_days=None))
    result = allowed["result"]
    top = result["results"][0]
    assert top["destination"]["market_id"] == 1013
    assert any("Sin límite de antigüedad" in warning for warning in result["warnings"])
    assert top["hops"][0]["freshness"]["status"] == "stale"

    only_old = run_loops(client, base_payload(max_price_age_days=120))
    assert any("obsoletos" in warning for warning in only_old["result"]["warnings"])
    assert only_old["result"]["results"][0]["destination"]["market_id"] == 1013


def test_planetary_carrier_permit_filters(client, spansh_mock):
    seed_base()
    with connection() as conn, conn:
        # Planetaria muy rentable: compra gold a 5000 y vende silver a 100.
        add_station(conn, 1010, S2, "Planet Port", is_planetary=1)
        add_quote(conn, 1010, "gold", sell_price=5000, demand=100)
        add_quote(conn, 1010, "silver", buy_price=100, supply=100)
        # Portaaviones con acceso restringido y muy rentable.
        add_station(
            conn,
            1011,
            S2,
            "Carrier X",
            type_="Drake-Class Carrier",
            is_player_owned=1,
            carrier_name="X-ABC",
            carrier_docking_access="Friends",
        )
        add_quote(conn, 1011, "gold", sell_price=4000, demand=100)
        add_quote(conn, 1011, "silver", buy_price=100, supply=100)
        # Sistema con permiso.
        add_system(conn, 3005, "Permit Land", 10.0, 0.0, 0.0, needs_permit=1)
        add_station(conn, 1020, 3005, "Permit Dock")
        add_quote(conn, 1020, "gold", sell_price=5000, demand=100)
        add_quote(conn, 1020, "silver", buy_price=100, supply=100)

    default = run_loops(client, base_payload())
    destinations = {item["destination"]["market_id"] for item in default["result"]["results"]}
    assert 1010 in destinations
    assert 1011 not in destinations
    assert 1020 not in destinations

    no_planetary = run_loops(client, base_payload(allow_planetary=False))
    for loop in no_planetary["result"]["results"]:
        assert all(stop["market_id"] != 1010 for stop in loop["stops"])
    assert no_planetary["result"]["results"][0]["destination"]["market_id"] == BETA

    owned_only = run_loops(client, base_payload(allow_planetary=False, allow_player_owned=True))
    for loop in owned_only["result"]["results"]:
        assert all(stop["market_id"] != 1011 for stop in loop["stops"])

    owned_restricted = run_loops(
        client,
        base_payload(
            allow_planetary=False,
            allow_player_owned=True,
            allow_restricted_access=True,
        ),
    )
    destinations = {
        item["destination"]["market_id"] for item in owned_restricted["result"]["results"]
    }
    assert 1011 in destinations
    carrier_loop = next(
        item
        for item in owned_restricted["result"]["results"]
        if item["destination"]["market_id"] == 1011
    )
    assert carrier_loop["stops"][-1]["station_name"] == "Carrier X"

    with_permit = run_loops(
        client,
        base_payload(
            allow_planetary=False,
            allow_permit_systems=True,
            top=10,
        ),
    )
    destinations = {item["destination"]["market_id"] for item in with_permit["result"]["results"]}
    assert 1020 in destinations


def test_prohibited_commodities(client, spansh_mock):
    seed_base()
    with connection() as conn, conn:
        add_station(conn, 1012, S2, "Banned Hub", prohibited=["gold"])
        add_quote(conn, 1012, "gold", sell_price=2500, demand=100)
        add_quote(conn, 1012, "tea", sell_price=800, demand=100)
        add_quote(conn, 1012, "silver", buy_price=100, supply=100)
    default = run_loops(client, base_payload())
    results = default["result"]["results"]
    banned = next(
        (loop for loop in results if any(stop["market_id"] == 1012 for stop in loop["stops"])),
        None,
    )
    assert banned is not None
    hop_to_banned = next(hop for hop in banned["hops"] if hop["to"]["market_id"] == 1012)
    assert hop_to_banned["commodity"] == "tea"
    assert any("commodity prohibida" in warning.lower() for warning in banned["warnings"])
    assert any("gold" in warning for warning in banned["warnings"])

    allowed = run_loops(
        client,
        base_payload(allow_prohibited=True, top=10),
    )
    results = allowed["result"]["results"]
    banned = next(
        loop for loop in results if any(stop["market_id"] == 1012 for stop in loop["stops"])
    )
    hop_to_banned = next(hop for hop in banned["hops"] if hop["to"]["market_id"] == 1012)
    assert hop_to_banned["commodity"] == "gold"
    assert not any("commodity prohibida" in warning.lower() for warning in banned["warnings"])


def test_pad_arrival_danger_and_hop_filters(client, spansh_mock):
    seed_base()
    with connection() as conn, conn:
        add_station(conn, 1014, S2, "Small Pad", has_large_pad=0, distance_to_arrival=5000.0)
        add_quote(conn, 1014, "gold", sell_price=5000, demand=100)
        add_quote(conn, 1014, "silver", buy_price=100, supply=100)

    default = run_loops(client, base_payload(cargo_capacity=8))
    assert default["result"]["results"][0]["destination"]["market_id"] == 1014

    no_large = run_loops(client, base_payload(requires_large_pad=True))
    assert no_large["result"]["results"][0]["destination"]["market_id"] == BETA
    assert no_large["result"]["results"][0]["destination"]["market_id"] == BETA
    for loop in no_large["result"]["results"]:
        assert all(stop["market_id"] != 1014 for stop in loop["stops"])

    near = run_loops(client, base_payload(max_distance_to_arrival_ls=1000))
    assert near["result"]["results"][0]["destination"]["market_id"] == BETA
    for loop in near["result"]["results"]:
        assert all(stop["market_id"] != 1014 for stop in loop["stops"])

    # S3 es Low (peligro 30): max_danger=10 excluye el loop de 3 paradas.
    no_danger = run_loops(client, base_payload(loop_size=3, max_danger=10))
    assert no_danger["result"]["count"] == 0
    assert no_danger["result"]["reasons"]
    with_danger = run_loops(client, base_payload(loop_size=3, max_danger=30))
    assert with_danger["result"]["results"][0]["totals"]["max_danger"]["score"] == 30

    # Distancia máxima entre saltos: 5 ly excluye todos los tramos; 12 ly permite 2 paradas.
    too_far = run_loops(client, base_payload(max_hop_distance_ly=5))
    assert too_far["result"]["count"] == 0
    assert any("max_hop_distance_ly" in reason for reason in too_far["result"]["reasons"])
    hop12 = run_loops(client, base_payload(max_hop_distance_ly=12))
    assert hop12["result"]["count"] == 2
    assert hop12["result"]["results"][0]["destination"]["market_id"] == 1014
    assert all(
        loop["totals"]["jumps"] == 2 for loop in hop12["result"]["results"]
    )
    hop3 = run_loops(client, base_payload(loop_size=3, max_hop_distance_ly=12))
    assert hop3["result"]["count"] == 0


def test_radius_limits_candidates(client, spansh_mock):
    seed_base()
    with connection() as conn, conn:
        add_system(conn, 4004, "Far Away", 120.0, 0.0, 0.0)
        add_station(conn, 1030, 4004, "Far Dock")
        add_quote(conn, 1030, "gold", sell_price=3000, demand=100)
        add_quote(conn, 1030, "silver", buy_price=100, supply=100)
    inside = run_loops(client, base_payload(max_hop_distance_ly=200))
    assert all(
        stop["market_id"] != 1030
        for loop in inside["result"]["results"]
        for stop in loop["stops"]
    )
    wide = run_loops(client, base_payload(max_hop_distance_ly=200, search_radius_ly=200))
    top = wide["result"]["results"][0]
    assert [stop["market_id"] for stop in top["stops"]] == [ALPHA, 1030]
    assert top["totals"]["distance_ly"] == 240.0
    assert wide["effective"]["search_radius_ly"] == 200


def test_min_supply_demand_and_non_uc_excluded(client, spansh_mock):
    seed_base()
    with connection() as conn, conn:
        add_station(conn, 1040, S2, "Other Faction", faction="Other Faction")
        add_quote(conn, 1040, "gold", buy_price=100, supply=100)
        add_quote(conn, 1040, "silver", sell_price=9000, demand=100)
    default = run_loops(client, base_payload())
    assert default["result"]["results"][0]["destination"]["market_id"] == BETA
    for loop in default["result"]["results"]:
        assert all(stop["market_id"] != 1040 for stop in loop["stops"])

    strict_demand = run_loops(client, base_payload(min_demand=200))
    assert strict_demand["result"]["count"] == 0
    strict_supply = run_loops(client, base_payload(min_supply=200))
    assert strict_supply["result"]["count"] == 0

    unknown_origin = client.post(
        "/api/routes/loops",
        json=base_payload(origin={"type": "station", "market_id": 1040}),
    )
    assert unknown_origin.status_code == 400
    assert unknown_origin.json()["error"]["code"] == "INVALID_REQUEST"


def test_top_n_and_validation_errors(client):
    seed_base()
    # Añade un segundo loop de 2 paradas con distinto beneficio.
    with connection() as conn, conn:
        add_station(conn, 1050, S2, "Extra Hub")
        add_quote(conn, 1050, "gold", sell_price=1800, demand=100)
        add_quote(conn, 1050, "silver", buy_price=400, supply=100)
    job = run_loops(client, base_payload(top=1))
    result = job["result"]
    assert result["count"] == 1
    assert result["results"][0]["id"] == "loop-1"
    assert result["results"][0]["totals"]["profit_total"] == 11200
    all_loops = run_loops(client, base_payload(top=10))
    assert all_loops["result"]["count"] >= 2
    profits = [item["totals"]["profit_total"] for item in all_loops["result"]["results"]]
    assert profits == sorted(profits, reverse=True)

    bad_payloads: list[dict[str, Any]] = [
        {},
        {"origin": {"type": "station"}},
        {"origin": {"type": "station", "system_name": "Origin"}},
        {"origin": {"type": "system"}},
        {"origin": {"type": "planet", "system_id64": S1}},
        {"origin": {"type": "station", "market_id": ALPHA}, "extra": 1},
        base_payload(loop_size=1),
        base_payload(loop_size=6),
        base_payload(top=0),
        base_payload(max_hop_distance_ly=0),
        base_payload(max_price_age_days=-1),
        base_payload(min_supply=0),
        base_payload(credits=-1),
        base_payload(cargo_capacity=0),
        base_payload(max_danger=101),
        base_payload(origin={"type": "station", "market_id": 999999}),
        base_payload(origin={"type": "system", "system_id64": 999999}),
        base_payload(destination={"type": "station", "market_id": 999999}),
    ]
    for payload in bad_payloads:
        resp = client.post("/api/routes/loops", json=payload)
        assert resp.status_code == 400, payload
        assert resp.json()["error"]["code"] == "INVALID_REQUEST", payload


def test_endpoint_and_destination_errors(client):
    seed_base()
    # Sistema sin estaciones UC.
    with connection() as conn, conn:
        add_system(conn, 5005, "Empty System", 5.0, 0.0, 0.0)
    empty_system = client.post(
        "/api/routes/loops",
        json=base_payload(origin={"type": "system", "system_id64": 5005}),
    )
    assert empty_system.status_code == 400
    assert "no tiene estaciones Union Cosmos con mercado" in empty_system.json()["error"]["message"]

    # Destino fuera del radio.
    with connection() as conn, conn:
        add_system(conn, 6006, "Distant", 300.0, 0.0, 0.0)
        add_station(conn, 1060, 6006, "Distant Dock")
        add_quote(conn, 1060, "gold", sell_price=2000, demand=100)
    far_dest = client.post(
        "/api/routes/loops",
        json=base_payload(destination={"type": "station", "market_id": 1060}),
    )
    assert far_dest.status_code == 400
    assert "fuera del radio" in far_dest.json()["error"]["message"]

    # Sin estado del comandante y sin valores explícitos.
    no_state = client.post(
        "/api/routes/loops",
        json={
            "origin": {"type": "station", "market_id": ALPHA},
            "loop_size": 2,
        },
    )
    assert no_state.status_code == 400
    message = no_state.json()["error"]["message"]
    assert "cargo_capacity" in message and "credits" in message


def test_commander_state_and_simulation_overrides(client, token):
    seed_base()
    now = iso_ago(minutes=2)
    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO commander_state(commander, cargo_capacity, credits, max_jump_range,"
            " event_timestamp, source, received_at)"
            " VALUES ('CMDR', 8, 10000, 53.5, ?, 'journal', ?)",
            (now, now),
        )
    payload = {"origin": {"type": "station", "market_id": ALPHA}, "loop_size": 2}
    real = run_loops(client, payload)
    assert real["effective"]["cargo_capacity"] == 8
    assert real["effective"]["credits"] == 10000
    assert real["effective"]["max_hop_distance_ly"] == 53.5
    assert real["result"]["count"] == 1

    overrides = client.put(
        "/api/commander/state/simulation",
        json={"credits": 5000, "cargo_capacity": 2, "max_jump_range": 20},
    )
    assert overrides.status_code == 200

    still_real = run_loops(client, payload)
    assert still_real["effective"]["cargo_capacity"] == 8
    assert still_real["effective"]["credits"] == 10000
    assert still_real["effective"]["max_hop_distance_ly"] == 53.5

    simulated = run_loops(client, {**payload, "simulation": True})
    assert simulated["effective"]["cargo_capacity"] == 2
    assert simulated["effective"]["credits"] == 5000
    assert simulated["effective"]["max_hop_distance_ly"] == 20
    assert simulated["result"]["results"][0]["totals"]["profit_total"] == 2800

    explicit = run_loops(client, {**payload, "cargo_capacity": 4, "credits": 9000})
    assert explicit["effective"]["cargo_capacity"] == 4
    assert explicit["effective"]["credits"] == 9000
    assert explicit["effective"]["max_hop_distance_ly"] == 53.5


def test_cached_markets_do_not_call_spansh(client, spansh_mock):
    seed_base()
    job = run_loops(client, base_payload())
    stats = job["result"]["stats"]
    assert stats["markets_fetched"] == 0
    assert stats["markets_stale_cache"] == 0
    assert spansh_mock.detail_calls() == []
    assert stats["candidates"] == 3
    assert stats["edges"] == 4


def test_expired_markets_are_refreshed_and_failures_fall_back(client, spansh_mock):
    seed_base()
    now = iso_ago(minutes=1)
    with connection() as conn, conn:
        conn.execute(
            "UPDATE markets SET fetched_at = ? WHERE market_id IN (?, ?)",
            (iso_ago(days=1), ALPHA, BETA),
        )
    spansh_mock.station_records[ALPHA] = {
        "market_id": ALPHA,
        "name": "Alpha One",
        "has_market": True,
        "market_updated_at": now,
        "market": [
            {"commodity": "gold", "buy_price": 1000, "sell_price": 0, "supply": 100, "demand": 0},
            {"commodity": "silver", "buy_price": 0, "sell_price": 900, "supply": 0, "demand": 100},
            {"commodity": "tea", "buy_price": 600, "sell_price": 600, "supply": 100, "demand": 100},
        ],
    }
    spansh_mock.station_records[BETA] = {
        "market_id": BETA,
        "name": "Beta One",
        "has_market": True,
        "market_updated_at": now,
        "market": [
            {"commodity": "gold", "buy_price": 0, "sell_price": 2000, "supply": 0, "demand": 100},
            {"commodity": "silver", "buy_price": 500, "sell_price": 0, "supply": 100, "demand": 0},
        ],
    }
    refreshed = run_loops(client, base_payload())
    stats = refreshed["result"]["stats"]
    assert stats["markets_fetched"] == 2
    assert stats["markets_failed"] == 0
    assert stats["markets_stale_cache"] == 0
    assert f"/api/station/{ALPHA}" in spansh_mock.detail_calls()
    assert f"/api/station/{BETA}" in spansh_mock.detail_calls()
    assert refreshed["result"]["results"][0]["totals"]["profit_total"] == 11200

    # Fallo de Spansh con caché previa: se usa la caché y se advierte.
    with connection() as conn, conn:
        conn.execute(
            "UPDATE markets SET fetched_at = ? WHERE market_id = ?",
            (iso_ago(days=1), ALPHA),
        )
    spansh_mock.fail_station.add(ALPHA)
    fallback = run_loops(client, base_payload())
    stats = fallback["result"]["stats"]
    assert stats["markets_fetched"] == 0
    assert stats["markets_failed"] == 1
    assert stats["markets_stale_cache"] == 1
    assert fallback["result"]["count"] == 1
    warnings = fallback["result"]["warnings"]
    assert any("No se pudo refrescar" in warning for warning in warnings)
    assert any("caché vencida" in warning for warning in warnings)


def test_refresh_limit_and_missing_anchor_data(client, spansh_mock):
    seed_base()
    with connection() as conn, conn:
        for index in range(11):
            mid = 2000 + index
            add_station(conn, mid, S1, f"Filler {index}")
            add_quote(conn, mid, "biowaste", buy_price=10, supply=10, fetched_at=iso_ago(days=1))
        for index in [ALPHA, BETA, GAMMA]:
            conn.execute(
                "UPDATE markets SET fetched_at = ? WHERE market_id = ?",
                (iso_ago(days=1), index),
            )
    # Todos los candidatos necesitan refresco (14); solo se intentan 10.
    job = run_loops(client, base_payload())
    stats = job["result"]["stats"]
    assert stats["markets_fetched"] + stats["markets_failed"] == 10
    assert stats["markets_deferred"] == 4
    warnings = job["result"]["warnings"]
    assert any("omitir" in warning.lower() or "omit" in warning.lower() for warning in warnings)
    assert any("No se pudo refrescar" in warning for warning in warnings)
    assert job["result"]["count"] >= 1

    # Ancla sin filas de mercado y con Spansh fallando: el job termina en error claro.
    with connection() as conn, conn:
        conn.execute("DELETE FROM markets WHERE market_id = ?", (ALPHA,))
    spansh_mock.fail_station.add(ALPHA)
    failed_id = start_loops(client, base_payload())
    failed = wait_job(client, failed_id)
    assert failed["status"] == "error"
    assert failed["error"]["code"] == "INVALID_REQUEST"
    assert "datos de mercado" in failed["error"]["message"]


def test_cancel_job_and_job_errors(client, monkeypatch):
    seed_base()
    with connection() as conn, conn:
        conn.execute(
            "UPDATE markets SET fetched_at = ? WHERE market_id = ?",
            (iso_ago(days=1), ALPHA),
        )
    entered = threading.Event()
    release = threading.Event()

    class BlockingClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get_station(self, _market_id):
            entered.set()
            release.wait(5.0)
            from app.sources.spansh import SpanshError

            raise SpanshError("fallo simulado tras cancelar")

    from app.sources import spansh

    monkeypatch.setattr(spansh, "build_client", lambda **_kwargs: BlockingClient())
    try:
        job_id = start_loops(client, base_payload())
        assert entered.wait(3.0)
        cancelled = client.post(f"/api/routes/jobs/{job_id}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
    finally:
        release.set()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if job_id not in jobs._cancel_events:
            break
        time.sleep(0.02)
    final = wait_job(client, job_id)
    assert final["status"] == "cancelled"
    assert final["result"] is None

    late_cancel = client.post(f"/api/routes/jobs/{job_id}/cancel")
    assert late_cancel.status_code == 409
    assert late_cancel.json()["error"]["code"] == "CONFLICT"

    assert client.get("/api/routes/jobs/" + "0" * 32).status_code == 404
    assert client.post("/api/routes/jobs/" + "0" * 32 + "/cancel").status_code == 404
    assert client.get("/api/routes/jobs/no-es-id").status_code == 404


def test_job_diagnostics_and_progress(client):
    seed_base()
    job = run_loops(client, base_payload())
    jobs_body = client.get("/api/diagnostics").json()
    assert any(item["id"] == job["job_id"] for item in jobs_body["last_jobs"])
    assert job["progress"]["stage"] == "completed"
    assert job["progress"]["loops_found"] >= 1
    assert job["progress"]["poll_count"] >= 1
