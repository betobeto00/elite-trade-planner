"""Tests de estaciones UC y mercados (fixtures simuladas, sin red)."""

from __future__ import annotations

import time

from app.db import connection
from tests.conftest import (
    FLAG_ONLY_MARKET_ID,
    OUTSIDE_MARKET_ID,
    PERMIT_SYSTEM_ID,
    RAJITO_ID,
    REEVES_MARKET_ID,
    iso_ago,
)

ORIGIN = f"origin={RAJITO_ID}"
NO_LIMIT = "max_price_age_days=null"


def sync_all(client) -> None:
    resp = client.post("/api/sync/spansh", json={"kind": "all"})
    assert resp.status_code == 202, resp.text
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        status = client.get("/api/sync/status").json()
        if not status["running"] and status["last_run"]["status"] != "running":
            assert status["last_run"]["status"] == "done", status
            return
        time.sleep(0.02)
    raise AssertionError("La sincronización no terminó a tiempo")


def names(body: dict) -> list[str]:
    return [item["name"] for item in body["stations"]]


def test_stations_default_filters(client, spansh_mock):
    sync_all(client)
    resp = client.get(f"/api/stations?{ORIGIN}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 2
    assert names(body) == ["Data No Flag Port", "Reeves Orbital"]
    assert body["origin"]["id64"] == RAJITO_ID
    assert body["origin"]["name"] == "Rajito"
    assert body["within_ly"] == 100
    assert body["max_price_age_days"] == 30
    assert any("prohibidas" in warning for warning in body["warnings"])

    reeves = next(item for item in body["stations"] if item["name"] == "Reeves Orbital")
    assert reeves["station_key"] == f"spansh:{REEVES_MARKET_ID}"
    assert reeves["market_id"] == REEVES_MARKET_ID
    assert reeves["type"] == "Orbis Starport"
    assert reeves["distance_from_origin_ly"] == 0.0
    assert reeves["system"] == {
        "id64": RAJITO_ID,
        "name": "Rajito",
        "security": "High",
        "government": "Dictatorship",
        "state": None,
        "needs_permit": False,
    }
    assert reeves["requires_permit"] is False
    assert reeves["has_market"] is True
    assert reeves["has_market_data"] is True
    assert reeves["has_large_pad"] is True
    assert reeves["large_pads"] == 7
    assert reeves["medium_pads"] == 12
    assert reeves["small_pads"] == 8
    assert reeves["distance_to_arrival_ls"] == 358.19
    assert reeves["is_planetary"] is False
    assert reeves["is_player_owned"] is False
    assert reeves["prohibited_commodities"] == ["Slaves"]
    assert reeves["services"] == ["Dock", "Market"]
    assert reeves["economies"] == ["Industrial"]
    assert reeves["visits"] == {"6h": 12, "24h": 45, "7d": 310, "30d": 900}
    assert reeves["trending_24h"] == 1.02
    assert reeves["market_updated_source"] == "spansh"
    assert reeves["freshness"]["status"] == "fresh"
    assert reeves["freshness"]["source"] == "spansh"
    assert reeves["freshness"]["market_updated_at"] == reeves["market_updated_at"]
    assert reeves["freshness"]["age_days"] >= 1.9
    assert reeves["danger"]["score"] == 0
    assert reeves["danger"]["state"] == "Boom"
    assert reeves["danger"]["unknown"] is False

    data_no_flag = body["stations"][0]
    assert data_no_flag["has_market"] is False
    assert data_no_flag["has_market_data"] is True
    assert data_no_flag["freshness"]["status"] == "recent"
    assert data_no_flag["market_updated_source"] == "spansh"
    assert data_no_flag["type"] is None


def test_unknown_freshness_and_age_limit(client, spansh_mock):
    sync_all(client)
    base = f"/api/stations?{ORIGIN}&has_market_data=false&has_market=true"
    unknown_ok = client.get(
        f"{base}&include_unknown_freshness=true&{NO_LIMIT}"
    ).json()
    assert unknown_ok["count"] == 1
    assert names(unknown_ok) == ["Flag Only Hub"]
    flag_only = unknown_ok["stations"][0]
    assert flag_only["freshness"]["status"] == "unknown"
    assert flag_only["freshness"]["source"] == "unknown"
    assert flag_only["freshness"]["market_updated_at"] is None
    assert flag_only["market_updated_at"] is None
    assert flag_only["market_updated_source"] is None
    assert flag_only["danger"]["score"] == 0
    assert any("Sin límite" in warning for warning in unknown_ok["warnings"])

    unknown_without_flag = client.get(
        f"{base}&include_unknown_freshness=true"
    ).json()
    assert unknown_without_flag["count"] == 0
    assert any("sin fecha" in warning for warning in unknown_without_flag["warnings"])

    without_unknown = client.get(f"{base}&{NO_LIMIT}").json()
    assert without_unknown["count"] == 0

    # Radio 200 ly sin límite de antigüedad: entra Fuera Dock (45 días, 161 ly).
    wide = client.get(f"/api/stations?{ORIGIN}&within_ly=200&{NO_LIMIT}").json()
    assert wide["count"] == 3
    assert set(names(wide)) == {"Reeves Orbital", "Data No Flag Port", "Fuera Dock"}
    outside = next(item for item in wide["stations"] if item["name"] == "Fuera Dock")
    assert outside["freshness"]["status"] == "old"
    assert outside["danger"]["score"] == 30
    assert outside["danger"]["label"] == "Medio"
    assert outside["is_planetary"] is True
    assert outside["distance_from_origin_ly"] > 160

    limited = client.get(f"/api/stations?{ORIGIN}&within_ly=200&max_price_age_days=30").json()
    assert limited["count"] == 2
    assert "Fuera Dock" not in names(limited)

    generous = client.get(f"/api/stations?{ORIGIN}&within_ly=200&max_price_age_days=120").json()
    assert generous["count"] == 3
    assert any("obsoletos" in warning for warning in generous["warnings"])

    fresh_only = client.get(f"/api/stations?{ORIGIN}&max_price_age_days=7").json()
    assert names(fresh_only) == ["Reeves Orbital"]


def test_player_owned_and_restricted_access(client, spansh_mock):
    sync_all(client)
    default = client.get(f"/api/stations?{ORIGIN}&{NO_LIMIT}").json()
    assert "Carrier X" not in names(default)

    owned = client.get(
        f"/api/stations?{ORIGIN}&allow_player_owned=true&{NO_LIMIT}"
    ).json()
    assert "Carrier X" not in names(owned)
    assert owned["count"] == 2

    allowed = client.get(
        f"/api/stations?{ORIGIN}&allow_player_owned=true&allow_restricted_access=true&{NO_LIMIT}"
    ).json()
    assert "Carrier X" in names(allowed)
    assert allowed["count"] == 3
    carrier = next(item for item in allowed["stations"] if item["name"] == "Carrier X")
    assert carrier["is_player_owned"] is True
    assert carrier["is_dssa_carrier"] is False
    assert carrier["carrier_name"] == "X-ABC"
    assert carrier["carrier_docking_access"] == "Friends"
    assert carrier["freshness"]["status"] == "stale"


def test_permit_planetary_and_danger_filters(client, spansh_mock):
    sync_all(client)
    params = f"/api/stations?{ORIGIN}&within_ly=200&{NO_LIMIT}"
    no_permit = client.get(params).json()
    assert "Permit Dock" not in names(no_permit)

    with_permit = client.get(f"{params}&allow_permit_systems=true").json()
    assert with_permit["count"] == 4
    permit = next(item for item in with_permit["stations"] if item["name"] == "Permit Dock")
    assert permit["requires_permit"] is True
    assert permit["system"]["needs_permit"] is True
    assert permit["danger"]["score"] == 15
    assert permit["danger"]["label"] == "Bajo"

    no_planetary = client.get(
        f"{params}&allow_permit_systems=true&allow_planetary=false"
    ).json()
    assert "Fuera Dock" not in names(no_planetary)
    assert no_planetary["count"] == 3

    safe = client.get(
        f"{params}&allow_permit_systems=true&max_danger=20"
    ).json()
    assert safe["count"] == 3
    assert "Fuera Dock" not in names(safe)

    safer = client.get(f"{params}&allow_permit_systems=true&max_danger=5").json()
    assert set(names(safer)) == {"Reeves Orbital", "Data No Flag Port"}


def test_unknown_danger_is_excluded_by_max_danger(client, spansh_mock):
    sync_all(client)
    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO systems(id64, name, x, y, z, security, controlling_minor_faction,"
            " synced_at) VALUES (5555, 'NoSec', 125.9375, -109.96875, 21.28125, NULL,"
            " 'Union Cosmos', ?)",
            (iso_ago(days=1),),
        )
        conn.execute(
            "INSERT INTO stations(station_key, market_id, system_id64, name,"
            " controlling_minor_faction, has_market, has_market_data, market_updated_at,"
            " market_updated_source, synced_at)"
            " VALUES ('spansh:3224558999', 3224558999, 5555, 'NoSec Dock', 'Union Cosmos',"
            " 1, 1, ?, 'spansh', ?)",
            (iso_ago(days=1), iso_ago(days=1)),
        )
    body = client.get(f"/api/stations?{ORIGIN}").json()
    station = next(item for item in body["stations"] if item["name"] == "NoSec Dock")
    assert station["danger"]["unknown"] is True
    assert station["danger"]["score"] is None
    assert station["danger"]["label"] == "Desconocido"

    filtered = client.get(f"/api/stations?{ORIGIN}&max_danger=100").json()
    assert "NoSec Dock" not in names(filtered)


def test_pads_arrival_type_visits_and_system_filters(client, spansh_mock):
    sync_all(client)
    large = client.get(f"/api/stations?{ORIGIN}&requires_large_pad=true").json()
    assert names(large) == ["Reeves Orbital"]

    near_arrival = client.get(
        f"/api/stations?{ORIGIN}&max_distance_to_arrival_ls=300"
    ).json()
    assert near_arrival["count"] == 0  # Reeves 358 ls; Data No Flag sin dato
    far_arrival = client.get(
        f"/api/stations?{ORIGIN}&max_distance_to_arrival_ls=400"
    ).json()
    assert names(far_arrival) == ["Reeves Orbital"]

    orbis = client.get(f"/api/stations?{ORIGIN}&type=Orbis%20Starport").json()
    assert names(orbis) == ["Reeves Orbital"]
    orbis_lower = client.get(f"/api/stations?{ORIGIN}&type=orbis%20starport").json()
    assert names(orbis_lower) == ["Reeves Orbital"]

    visits = client.get(f"/api/stations?{ORIGIN}&min_visits_30d=900").json()
    assert names(visits) == ["Reeves Orbital"]
    visits_high = client.get(f"/api/stations?{ORIGIN}&min_visits_30d=901").json()
    assert visits_high["count"] == 0
    trending = client.get(f"/api/stations?{ORIGIN}&min_trending_24h=1.0").json()
    assert names(trending) == ["Reeves Orbital"]
    trending_high = client.get(f"/api/stations?{ORIGIN}&min_trending_24h=2").json()
    assert trending_high["count"] == 0

    by_system = client.get(
        f"/api/stations?origin={RAJITO_ID}&system_id64={PERMIT_SYSTEM_ID}"
        f"&within_ly=200&allow_permit_systems=true&{NO_LIMIT}"
    ).json()
    assert names(by_system) == ["Permit Dock"]


def test_origin_defaults_and_validation_errors(client, spansh_mock):
    sync_all(client)
    assert client.get("/api/stations").status_code == 400
    missing = client.get("/api/stations?origin=no-existe")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO commander_state(commander, system_name, system_id64, x, y, z,"
            " event_timestamp, source, received_at)"
            " VALUES ('CMDR', 'Rajito', ?, 125.9375, -109.96875, 21.28125, ?, 'journal', ?)",
            (RAJITO_ID, iso_ago(minutes=5), iso_ago(minutes=5)),
        )
    by_cmdr = client.get("/api/stations")
    assert by_cmdr.status_code == 200
    assert by_cmdr.json()["origin"]["id64"] == RAJITO_ID
    assert by_cmdr.json()["count"] == 2

    by_name = client.get("/api/stations?origin=rajito")
    assert by_name.status_code == 200
    assert by_name.json()["origin"]["name"] == "Rajito"

    bad_queries = [
        f"{ORIGIN}&within_ly=0",
        f"{ORIGIN}&within_ly=abc",
        f"{ORIGIN}&sort=foo",
        f"{ORIGIN}&limit=0",
        f"{ORIGIN}&limit=201",
        f"{ORIGIN}&offset=-1",
        f"{ORIGIN}&max_price_age_days=abc",
        f"{ORIGIN}&max_price_age_days=-1",
        f"{ORIGIN}&max_danger=101",
        f"{ORIGIN}&max_danger=abc",
        "origin=1&system_id64=0",
        f"{ORIGIN}&max_distance_to_arrival_ls=-5",
        f"{ORIGIN}&min_visits_30d=-1",
        f"{ORIGIN}&min_trending_24h=-1",
        f"{ORIGIN}&has_market=quizas",
    ]
    for query in bad_queries:
        resp = client.get(f"/api/stations?{query}")
        assert resp.status_code == 400, query
        assert resp.json()["error"]["code"] == "INVALID_REQUEST", query


def test_sort_and_pagination(client, spansh_mock):
    sync_all(client)
    base = f"/api/stations?{ORIGIN}&within_ly=200&allow_permit_systems=true&{NO_LIMIT}"
    by_name = client.get(f"{base}&sort=name").json()
    assert names(by_name) == [
        "Data No Flag Port",
        "Fuera Dock",
        "Permit Dock",
        "Reeves Orbital",
    ]

    by_freshness = client.get(f"{base}&sort=freshness").json()
    assert names(by_freshness) == [
        "Permit Dock",
        "Reeves Orbital",
        "Data No Flag Port",
        "Fuera Dock",
    ]

    by_danger = client.get(f"{base}&sort=danger").json()
    assert names(by_danger)[:2] == ["Data No Flag Port", "Reeves Orbital"]
    assert names(by_danger)[2:] == ["Permit Dock", "Fuera Dock"]

    by_distance = client.get(f"{base}&sort=distance_ly").json()
    assert names(by_distance) == [
        "Data No Flag Port",
        "Reeves Orbital",
        "Fuera Dock",
        "Permit Dock",
    ]

    by_arrival = client.get(f"/api/stations?{ORIGIN}&sort=distance_to_arrival_ls").json()
    assert names(by_arrival) == ["Reeves Orbital", "Data No Flag Port"]

    page = client.get(f"{base}&sort=name&limit=1&offset=1").json()
    assert page["count"] == 4
    assert names(page) == ["Fuera Dock"]


def test_station_detail_and_404(client, spansh_mock):
    sync_all(client)
    resp = client.get(f"/api/stations/{REEVES_MARKET_ID}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Reeves Orbital"
    assert body["prohibited_commodities"] == ["Slaves"]
    assert body["services"] == ["Dock", "Market"]
    assert body["economies"] == ["Industrial"]
    assert body["freshness"]["status"] == "fresh"
    assert body["danger"]["score"] == 0
    assert body["danger"]["state"] == "Boom"
    assert isinstance(body["raw"], dict)
    assert "market" not in body["raw"]

    flag_only = client.get(f"/api/stations/{FLAG_ONLY_MARKET_ID}").json()
    assert flag_only["name"] == "Flag Only Hub"
    assert flag_only["has_market"] is True
    assert flag_only["has_market_data"] is False
    assert flag_only["freshness"]["status"] == "unknown"
    assert flag_only["type"] is None

    assert client.get("/api/stations/123456789").status_code == 404

    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO stations(station_key, market_id, system_id64, name,"
            " controlling_minor_faction, has_market, synced_at)"
            " VALUES ('spansh:3224558998', 3224558998, ?, 'Ajena', 'Otra Faccion', 1, ?)",
            (RAJITO_ID, iso_ago(days=1)),
        )
    other = client.get("/api/stations/3224558998")
    assert other.status_code == 404
    assert other.json()["error"]["code"] == "NOT_FOUND"
    assert client.get("/api/stations/3224558998/market").status_code == 404


def _reeves_detail(new_timestamp: str, *, sell_price: int) -> dict:
    return {
        "record": {
            "market_id": REEVES_MARKET_ID,
            "name": "Reeves Orbital",
            "has_market": True,
            "market_updated_at": new_timestamp,
            "market": [
                {
                    "commodity": "Gold",
                    "category": "Metals",
                    "buy_price": 0,
                    "sell_price": sell_price,
                    "supply": 0,
                    "demand": 5000,
                }
            ],
        }
    }


def test_market_uses_fresh_cache_without_calling_spansh(client, spansh_mock):
    sync_all(client)
    before = len(spansh_mock.detail_calls())
    resp = client.get(f"/api/stations/{REEVES_MARKET_ID}/market")
    assert resp.status_code == 200
    body = resp.json()
    assert body["cached"] is True
    assert body["cache_stale"] is False
    assert body["error"] is None
    assert body["station"]["market_id"] == REEVES_MARKET_ID
    assert body["freshness"]["status"] == "fresh"
    assert len(body["commodities"]) == 2
    gold = next(item for item in body["commodities"] if item["commodity"] == "gold")
    assert gold["display_name"] == "Gold"
    assert gold["buy_price"] == 0
    assert gold["sell_price"] == 49000
    assert gold["supply"] == 0
    assert gold["demand"] == 1000
    assert gold["category"] == "Metals"
    assert gold["source"] == "spansh"
    assert gold["quote_updated_at"] == body["station"]["market_updated_at"]
    medicines = next(
        item for item in body["commodities"] if item["commodity"] == "advanced_medicines"
    )
    assert medicines["display_name"] == "Advanced Medicines"
    assert medicines["buy_price"] == 500
    assert body["export_commodities"] == ["advanced_medicines"]
    assert body["import_commodities"] == ["gold"]
    assert body["updated_at"] is not None
    assert len(spansh_mock.detail_calls()) == before


def test_market_expired_cache_refreshes_from_station_detail(client, spansh_mock):
    sync_all(client)
    with connection() as conn, conn:
        conn.execute(
            "UPDATE markets SET fetched_at = ? WHERE market_id = ?",
            (iso_ago(days=1), OUTSIDE_MARKET_ID),
        )
    new_ts = iso_ago(minutes=5)
    spansh_mock.station_records[OUTSIDE_MARKET_ID] = {
        "market_id": OUTSIDE_MARKET_ID,
        "name": "Fuera Dock",
        "has_market": True,
        "type": "Outpost",
        "services": ["Dock", "Outfitting"],
        "market_updated_at": new_ts,
        "market": [
            {
                "commodity": "Gold",
                "category": "Metals",
                "buy_price": 39000,
                "sell_price": 45000,
                "supply": 10,
                "demand": 20,
            }
        ],
    }
    resp = client.get(f"/api/stations/{OUTSIDE_MARKET_ID}/market")
    assert resp.status_code == 200
    body = resp.json()
    assert body["cached"] is False
    assert body["cache_stale"] is False
    assert body["error"] is None
    assert body["freshness"]["status"] == "fresh"
    assert body["freshness"]["market_updated_at"] == new_ts
    assert len(body["commodities"]) == 1
    gold = body["commodities"][0]
    assert gold["buy_price"] == 39000
    assert gold["sell_price"] == 45000
    assert gold["quote_updated_at"] == new_ts
    assert gold["source"] == "spansh"
    assert body["station"]["type"] == "Outpost"
    assert body["station"]["services"] == ["Dock", "Outfitting"]
    assert body["station"]["market_updated_at"] == new_ts
    assert body["station"]["market_updated_source"] == "spansh"
    assert f"/api/station/{OUTSIDE_MARKET_ID}" in spansh_mock.detail_calls()

    with connection() as conn:
        rows = conn.execute(
            "SELECT COUNT(*) FROM markets WHERE market_id = ?", (OUTSIDE_MARKET_ID,)
        ).fetchone()[0]
        assert rows == 1
        station = conn.execute(
            "SELECT has_market_data FROM stations WHERE market_id = ?", (OUTSIDE_MARKET_ID,)
        ).fetchone()
        assert station["has_market_data"] == 1


def test_market_failure_returns_stale_cache_or_502(client, spansh_mock):
    sync_all(client)
    with connection() as conn, conn:
        conn.execute(
            "UPDATE markets SET fetched_at = ? WHERE market_id = ?",
            (iso_ago(days=1), OUTSIDE_MARKET_ID),
        )
    spansh_mock.fail_station.add(OUTSIDE_MARKET_ID)
    fallback = client.get(f"/api/stations/{OUTSIDE_MARKET_ID}/market")
    assert fallback.status_code == 200
    body = fallback.json()
    assert body["cached"] is True
    assert body["cache_stale"] is True
    assert "No se pudo actualizar" in body["error"]
    assert body["commodities"][0]["buy_price"] == 37000
    assert body["freshness"]["status"] == "old"

    # Sin caché previa, un fallo de Spansh es 502 UPSTREAM_ERROR.
    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO stations(station_key, market_id, system_id64, name,"
            " controlling_minor_faction, has_market, has_market_data, synced_at)"
            " VALUES ('spansh:3224558200', 3224558200, ?, 'Sin Cache', 'Union Cosmos',"
            " 1, 0, ?)",
            (RAJITO_ID, iso_ago(days=1)),
        )
    spansh_mock.fail_station.add(3224558200)
    no_cache = client.get("/api/stations/3224558200/market")
    assert no_cache.status_code == 502
    assert no_cache.json()["error"]["code"] == "UPSTREAM_ERROR"
    refresh = client.post("/api/stations/3224558200/refresh")
    assert refresh.status_code == 502


def test_market_refresh_force_and_busy(client, spansh_mock):
    from app.services import stations as stations_service

    sync_all(client)
    new_ts = iso_ago(minutes=1)
    spansh_mock.station_records[REEVES_MARKET_ID] = _reeves_detail(
        new_ts, sell_price=51000
    )["record"]
    resp = client.post(f"/api/stations/{REEVES_MARKET_ID}/refresh")
    assert resp.status_code == 200
    body = resp.json()
    assert body["cached"] is False
    assert body["cache_stale"] is False
    assert body["error"] is None
    gold = next(item for item in body["commodities"] if item["commodity"] == "gold")
    assert gold["sell_price"] == 51000
    assert gold["quote_updated_at"] == new_ts
    assert body["freshness"]["market_updated_at"] == new_ts
    assert f"/api/station/{REEVES_MARKET_ID}" in spansh_mock.detail_calls()

    # Mismo mercado en vuelo: el refresco explícito responde 429.
    stations_service._inflight.add(REEVES_MARKET_ID)
    try:
        busy = client.post(f"/api/stations/{REEVES_MARKET_ID}/refresh")
        assert busy.status_code == 429
        assert busy.json()["error"]["code"] == "RATE_LIMITED"
        # Caché aún fresca: el GET sigue respondiendo 200 sin pedir a Spansh.
        cached = client.get(f"/api/stations/{REEVES_MARKET_ID}/market")
        assert cached.status_code == 200
        assert cached.json()["cached"] is True
        assert cached.json()["cache_stale"] is False
        # Caché vencida mientras hay refresco en vuelo: fallback cache_stale.
        with connection() as conn, conn:
            conn.execute(
                "UPDATE markets SET fetched_at = ? WHERE market_id = ?",
                (iso_ago(days=1), REEVES_MARKET_ID),
            )
        fallback = client.get(f"/api/stations/{REEVES_MARKET_ID}/market")
        assert fallback.status_code == 200
        assert fallback.json()["cached"] is True
        assert fallback.json()["cache_stale"] is True
        assert "Actualización en curso" in fallback.json()["error"]
    finally:
        stations_service._inflight.discard(REEVES_MARKET_ID)


def test_market_ttl_uses_settings(client, spansh_mock):
    sync_all(client)
    with connection() as conn, conn:
        conn.execute(
            "UPDATE markets SET fetched_at = ? WHERE market_id = ?",
            (iso_ago(hours=2), REEVES_MARKET_ID),
        )
    spansh_mock.station_records[REEVES_MARKET_ID] = _reeves_detail(
        iso_ago(minutes=2), sell_price=49500
    )["record"]
    # TTL por defecto 6 h: 2 h aún es válido, no llama a Spansh.
    first = client.get(f"/api/stations/{REEVES_MARKET_ID}/market").json()
    assert first["cached"] is True
    assert first["cache_stale"] is False
    assert f"/api/station/{REEVES_MARKET_ID}" not in spansh_mock.detail_calls()

    updated = client.put("/api/settings", json={"spansh": {"market_cache_ttl_hours": 1}})
    assert updated.status_code == 200
    second = client.get(f"/api/stations/{REEVES_MARKET_ID}/market").json()
    assert second["cached"] is False
    assert second["cache_stale"] is False
    gold = next(item for item in second["commodities"] if item["commodity"] == "gold")
    assert gold["sell_price"] == 49500
    assert f"/api/station/{REEVES_MARKET_ID}" in spansh_mock.detail_calls()
