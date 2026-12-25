"""Tests de sincronización Spansh (fixtures simuladas, sin red)."""

from __future__ import annotations

import json
import threading
import time

from app.db import connection, ensure_db
from tests.conftest import (
    CARRIER_MARKET_ID,
    DATA_NO_FLAG_MARKET_ID,
    FLAG_ONLY_MARKET_ID,
    OUTSIDE_MARKET_ID,
    OUTSIDE_SYSTEM_ID,
    PERMIT_MARKET_ID,
    PERMIT_SYSTEM_ID,
    RAJITO_ID,
    REEVES_MARKET_ID,
)


def wait_sync(client, *, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    status = {}
    while time.monotonic() < deadline:
        status = client.get("/api/sync/status").json()
        if not status["running"] and status["last_run"]["status"] != "running":
            return status
        time.sleep(0.02)
    raise AssertionError(f"La sincronización no terminó a tiempo: {status}")


def run_sync(client, kind: str = "all") -> dict:
    resp = client.post("/api/sync/spansh", json={"kind": kind})
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["status"] == "running"
    assert isinstance(body["sync_id"], int)
    status = wait_sync(client)
    assert status["last_run"]["id"] == body["sync_id"]
    return status


def test_sync_status_empty(client):
    body = client.get("/api/sync/status").json()
    assert body == {"running": False, "last_run": None}


def test_sync_validation(client, spansh_mock):
    for packet in ({"kind": "otro"}, {"kind": 1}, {"extra": True}):
        resp = client.post("/api/sync/spansh", json=packet)
        assert resp.status_code == 400, packet
        assert resp.json()["error"]["code"] == "INVALID_REQUEST"
    # Sin cuerpo también es válido (kind=all por defecto).
    resp = client.post("/api/sync/spansh")
    assert resp.status_code == 202
    assert wait_sync(client)["last_run"]["status"] == "done"


def test_full_sync_paginates_and_stores_universe(client, spansh_mock):
    status = run_sync(client, "all")
    run = status["last_run"]
    assert status["running"] is False
    assert run["kind"] == "all"
    assert run["status"] == "done"
    assert run["error"] is None
    assert run["finished_at"] is not None
    counts = run["counts"]
    assert counts["systems_uc"] == 102
    assert counts["stations_uc"] == 106
    assert counts["stations_with_market"] == 5
    assert counts["stations_with_market_data"] == 5
    assert counts["market_quotes"] == 6
    assert counts["extra_systems"] == 1
    assert counts["skipped_stations"] == 0
    assert counts["stage"] == "completed"

    posts = [(path, meta) for method, path, meta in spansh_mock.calls if method == "POST"]
    system_pages = [meta["page"] for path, meta in posts if path == "/api/systems/search"]
    station_pages = [meta["page"] for path, meta in posts if path == "/api/stations/search"]
    assert system_pages == [0, 1]
    assert station_pages == [0, 1]
    for _, meta in posts:
        assert meta["filters"] == {"controlling_minor_faction": {"value": "Union Cosmos"}}
        assert meta["size"] == 100
    # Sistemas no UC con estaciones UC se piden por detalle.
    assert "/api/system/999" in spansh_mock.detail_calls()

    with connection() as conn:
        systems = conn.execute("SELECT COUNT(*) FROM systems").fetchone()[0]
        assert systems == 103
        stations = conn.execute("SELECT COUNT(*) FROM stations").fetchone()[0]
        assert stations == 106
        assert conn.execute("SELECT COUNT(*) FROM markets").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM commodities").fetchone()[0] == 2

        rajito = conn.execute(
            "SELECT * FROM systems WHERE id64 = ?", (RAJITO_ID,)
        ).fetchone()
        assert rajito["name"] == "Rajito"
        assert rajito["security"] == "High"
        assert rajito["controlling_minor_faction_state"] == "Boom"
        assert rajito["state"] is None
        assert rajito["needs_permit"] == 0
        assert "raw_excluded" in rajito["raw_json"]

        permit_system = conn.execute(
            "SELECT needs_permit FROM systems WHERE id64 = ?", (PERMIT_SYSTEM_ID,)
        ).fetchone()
        assert permit_system["needs_permit"] == 1

        outside_system = conn.execute(
            "SELECT * FROM systems WHERE id64 = ?", (OUTSIDE_SYSTEM_ID,)
        ).fetchone()
        assert outside_system["name"] == "Fuera"
        assert outside_system["x"] == 10.0
        assert outside_system["security"] == "Low"
        assert outside_system["controlling_minor_faction"] == "Other Faction"

        reeves = conn.execute(
            "SELECT * FROM stations WHERE market_id = ?", (REEVES_MARKET_ID,)
        ).fetchone()
        assert reeves["station_key"] == f"spansh:{REEVES_MARKET_ID}"
        assert reeves["name"] == "Reeves Orbital"
        assert reeves["type"] == "Orbis Starport"
        assert reeves["has_market"] == 1
        assert reeves["has_market_data"] == 1
        assert reeves["has_large_pad"] == 1
        assert reeves["large_pads"] == 7
        assert reeves["medium_pads"] == 12
        assert reeves["small_pads"] == 8
        assert reeves["distance_to_arrival"] == 358.19
        assert reeves["is_planetary"] == 0
        assert reeves["is_player_owned"] == 0
        assert reeves["requires_permit"] == 0
        assert json.loads(reeves["prohibited_commodities_json"]) == ["slaves"]
        assert json.loads(reeves["services_json"]) == ["Dock", "Market"]
        assert json.loads(reeves["economies_json"]) == ["Industrial"]
        assert reeves["visits_6h"] == 12
        assert reeves["visits_30d"] == 900
        assert reeves["visits_all_time"] == 5000
        assert reeves["trending_24h"] == 1.02
        assert reeves["market_updated_at"] is not None
        assert reeves["market_updated_source"] == "spansh"
        assert reeves["controlling_minor_faction"] == "Union Cosmos"
        assert "market" not in json.loads(reeves["raw_json"])

        flag_only = conn.execute(
            "SELECT * FROM stations WHERE market_id = ?", (FLAG_ONLY_MARKET_ID,)
        ).fetchone()
        assert flag_only["type"] is None
        assert flag_only["has_market"] == 1
        assert flag_only["has_market_data"] == 0
        assert flag_only["market_updated_at"] is None
        assert flag_only["market_updated_source"] is None

        data_no_flag = conn.execute(
            "SELECT * FROM stations WHERE market_id = ?", (DATA_NO_FLAG_MARKET_ID,)
        ).fetchone()
        assert data_no_flag["has_market"] == 0
        assert data_no_flag["has_market_data"] == 1
        assert data_no_flag["market_updated_at"] is not None

        outside = conn.execute(
            "SELECT * FROM stations WHERE market_id = ?", (OUTSIDE_MARKET_ID,)
        ).fetchone()
        assert outside["system_id64"] == OUTSIDE_SYSTEM_ID
        assert outside["is_planetary"] == 1
        assert outside["requires_permit"] == 0

        carrier = conn.execute(
            "SELECT * FROM stations WHERE market_id = ?", (CARRIER_MARKET_ID,)
        ).fetchone()
        assert carrier["is_player_owned"] == 1
        assert carrier["is_dssa_carrier"] == 0
        assert carrier["carrier_name"] == "X-ABC"
        assert carrier["carrier_docking_access"] == "Friends"
        assert carrier["has_large_pad"] == 0

        permit_station = conn.execute(
            "SELECT * FROM stations WHERE market_id = ?", (PERMIT_MARKET_ID,)
        ).fetchone()
        assert permit_station["requires_permit"] == 1

        filler = conn.execute(
            "SELECT station_key FROM stations WHERE name = 'Filler Station 001'"
        ).fetchone()
        assert filler["station_key"] == f"spansh:nm:{RAJITO_ID}:filler-station-001"

        gold = conn.execute(
            "SELECT * FROM markets WHERE market_id = ? AND commodity = 'gold'",
            (REEVES_MARKET_ID,),
        ).fetchone()
        assert gold["sell_price"] == 49000
        assert gold["demand"] == 1000
        assert gold["source"] == "spansh"
        assert gold["category"] == "Metals"
        assert gold["quote_updated_at"] == reeves["market_updated_at"]
        assert gold["fetched_at"] is not None

        medicines = conn.execute(
            "SELECT * FROM markets WHERE market_id = ? AND commodity = 'advanced_medicines'",
            (REEVES_MARKET_ID,),
        ).fetchone()
        assert medicines["buy_price"] == 500
        commodity = conn.execute(
            "SELECT display_name, category FROM commodities"
            " WHERE commodity_key = 'advanced_medicines'"
        ).fetchone()
        assert commodity["display_name"] == "Advanced Medicines"
        assert commodity["category"] == "Medicines"

    health = client.get("/api/health").json()
    assert health["spansh"]["last_sync_at"] == run["finished_at"]
    assert health["spansh"]["last_error"] is None


def test_sync_kind_systems_only(client, spansh_mock):
    status = run_sync(client, "systems")
    counts = status["last_run"]["counts"]
    assert counts["systems_uc"] == 102
    assert counts["stations_uc"] == 0
    with connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM systems").fetchone()[0] == 102
        assert conn.execute("SELECT COUNT(*) FROM stations").fetchone()[0] == 0


def test_sync_kind_stations_without_systems_syncs_systems_first(client, spansh_mock):
    status = run_sync(client, "stations")
    counts = status["last_run"]["counts"]
    assert status["last_run"]["kind"] == "stations"
    assert counts["systems_uc"] == 102
    assert counts["stations_uc"] == 106
    assert counts["extra_systems"] == 1


def test_sync_error_is_recorded_and_health_reports_it(client, spansh_mock):
    spansh_mock.fail_search.add("/api/systems/search")
    status = run_sync(client, "systems")
    run = status["last_run"]
    assert run["status"] == "error"
    assert run["error"]
    assert "500" in run["error"]
    health = client.get("/api/health").json()
    assert health["spansh"]["last_error"] == run["error"]


def test_sync_rejects_concurrent_run_and_interrupted_is_recovered(client, monkeypatch):
    from app.sources import spansh

    entered = threading.Event()
    release = threading.Event()

    class SlowClient:
        def __enter__(self):
            entered.set()
            release.wait(3.0)
            return self

        def __exit__(self, *args):
            return False

        def search_systems(self, **_kwargs):
            return {"count": 0, "results": []}

    monkeypatch.setattr(spansh, "build_client", lambda **_kwargs: SlowClient())
    try:
        first = client.post("/api/sync/spansh", json={"kind": "systems"})
        assert first.status_code == 202
        assert entered.wait(2.0)
        second = client.post("/api/sync/spansh", json={"kind": "systems"})
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "CONFLICT"
    finally:
        release.set()
    status = wait_sync(client)
    assert status["last_run"]["status"] == "done"

    # Un sync_run 'running' huérfano se marca como error al consultar estado.
    ensure_db()
    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO sync_runs(kind, status, started_at, counts_json)"
            " VALUES ('all', 'running', '2026-12-24T00:00:00Z', '{}')"
        )
    status = client.get("/api/sync/status").json()
    assert status["running"] is False
    assert status["last_run"]["status"] == "error"
    assert "interrumpida" in status["last_run"]["error"].lower()
