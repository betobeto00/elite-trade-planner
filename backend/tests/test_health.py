"""Tests de Fase 1: salud, ajustes, diagnóstico, DB y ausencia de secretos."""

from __future__ import annotations

import json
import sqlite3

from app.config import ensure_runtime_files, load_bridge, load_config
from app.db import connection, db_path, ensure_db


def test_health_ok_contract(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"
    assert body["db"] == "ok"
    assert body["edmc_bridge"] == {"last_event_at": None, "connected": False}
    assert body["spansh"] == {"last_sync_at": None, "last_error": None}


def test_runtime_files_and_secrets(env):
    paths = ensure_runtime_files()
    assert paths["config"].is_file()
    assert paths["bridge"].is_file()
    assert (env / "data").is_dir()
    assert (env / "logs").is_dir()

    bridge = load_bridge()
    assert bridge["url"].startswith("http")
    assert len(bridge["token"]) == 64
    token_before = bridge["token"]
    assert load_bridge()["token"] == token_before

    config = load_config()
    assert config["port"] == 8787
    assert config["allow_player_owned"] is False
    assert config["min_supply"] == 1


def test_db_migration_and_idempotence(env):
    ensure_db()
    ensure_db()
    assert db_path().is_file()
    with connection() as conn:
        version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        assert version == 1
        applied = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
        assert applied == 1
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert journal.lower() == "wal"
        foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert foreign_keys == 1
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {
            "systems",
            "stations",
            "commodities",
            "markets",
            "commander_state",
            "ingest_events",
            "journal_cursors",
            "jobs",
            "sync_runs",
            "sim_profiles",
            "app_settings",
        } <= tables
        views = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='view'")
        }
        assert {"v_station_freshness", "v_stations_full"} <= views


def test_foreign_key_enforced(env):
    ensure_db()
    try:
        with connection() as conn, conn:
            conn.execute(
                "INSERT INTO stations(station_key, system_id64, name, synced_at)"
                " VALUES ('spansh:1', 999999, 'Fantasma', '2026-12-24T00:00:00Z')"
            )
    except sqlite3.IntegrityError:
        pass
    else:
        raise AssertionError("La FK de stations.system_id64 no se aplicó")


def test_settings_never_exposes_token(client, token):
    for path in ("/api/settings", "/api/health", "/api/diagnostics", "/api/bridge/status"):
        resp = client.get(path)
        assert resp.status_code in (200, 404)
        assert token not in resp.text
        assert "token" not in resp.text.lower()


def test_bridge_status_hides_token(client, token):
    resp = client.get("/api/bridge/status")
    assert resp.status_code == 404  # ruta de Fase 0 retirada; el estado va en /api/settings
    assert token not in resp.text


def test_settings_get_has_defaults_and_bridge(client):
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    body = resp.json()
    defaults = body["defaults"]
    assert defaults["search_radius_ly"] == 100
    assert defaults["max_price_age_days"] == 30
    assert defaults["loop_size"] == 2
    assert defaults["max_candidates"] == 5
    assert defaults["top"] == 5
    assert defaults["allow_planetary"] is True
    assert defaults["allow_player_owned"] is False
    assert defaults["allow_restricted_access"] is False
    assert defaults["allow_permit_systems"] is False
    assert defaults["allow_prohibited"] is False
    assert defaults["requires_large_pad"] is False
    assert defaults["max_distance_to_arrival_ls"] is None
    assert defaults["min_supply"] == 1
    assert defaults["min_demand"] == 1
    assert defaults["max_danger"] is None
    spansh = body["spansh"]
    assert spansh["min_interval_seconds"] == 1.0
    assert spansh["market_cache_ttl_hours"] == 6
    assert spansh["job_poll_seconds"] == 2.0
    assert body["server"] == {"port": 8787}
    assert body["bridge"] == {"connected": False, "last_event_at": None, "outbox_pending": 0}


def test_settings_put_persists_and_validates(client, env):
    resp = client.put(
        "/api/settings",
        json={
            "defaults": {"search_radius_ly": 50, "allow_player_owned": True, "max_danger": 40},
            "spansh": {"min_interval_seconds": 2.0, "market_cache_ttl_hours": 12},
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["defaults"]["search_radius_ly"] == 50
    assert body["defaults"]["allow_player_owned"] is True
    assert body["defaults"]["max_danger"] == 40
    assert body["spansh"]["min_interval_seconds"] == 2.0
    assert body["spansh"]["market_cache_ttl_hours"] == 12

    on_disk = json.loads((env / "config.json").read_text(encoding="utf-8"))
    assert on_disk["search_radius_ly"] == 50
    assert on_disk["spansh_min_interval_seconds"] == 2.0

    again = client.get("/api/settings").json()
    assert again["defaults"]["search_radius_ly"] == 50

    invalid_cases = [
        {"defaults": {"search_radius_ly": 0}},
        {"defaults": {"search_radius_ly": 1001}},
        {"defaults": {"loop_size": 1}},
        {"defaults": {"loop_size": 6}},
        {"defaults": {"allow_planetary": "true"}},
        {"defaults": {"min_supply": 0}},
        {"defaults": {"max_danger": 101}},
        {"defaults": {"desconocido": 1}},
        {"spansh": {"min_interval_seconds": 0.4}},
        {"spansh": {"market_cache_ttl_hours": 0}},
        {"otro": {}},
        {},
    ]
    for packet in invalid_cases:
        bad = client.put("/api/settings", json=packet)
        assert bad.status_code == 400, packet
        assert bad.json()["error"]["code"] == "INVALID_REQUEST"
        assert token_not_in(bad)

    unchanged = client.get("/api/settings").json()
    assert unchanged["defaults"]["search_radius_ly"] == 50


def token_not_in(resp) -> bool:
    return "token" not in resp.text.lower()


def test_settings_put_rejects_bad_json(client, token):
    resp = client.put(
        "/api/settings",
        content=b"{no-json",
        headers={"content-type": "application/json"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "INVALID_REQUEST"
    assert token not in resp.text


def test_diagnostics_shape_and_content(client, env, token):
    ensure_db()
    resp = client.get("/api/diagnostics")
    assert resp.status_code == 200
    body = resp.json()
    assert body["version"] == "0.1.0"
    assert body["db"]["status"] == "ok"
    assert body["db"]["schema_version"] == 1
    assert isinstance(body["db"]["size_bytes"], int)
    assert body["counts"]["systems"] == 0
    assert body["counts"]["stations"] == 0
    assert body["counts"]["markets"] == 0
    assert body["counts"]["ingest_events"] == 0
    assert body["last_sync_runs"] == []
    assert body["last_jobs"] == []
    assert body["ingest"] == {"total": 0, "last_event_at": None}
    assert body["logs"]["available"] is True
    assert isinstance(body["logs"]["lines"], list)
    assert token not in resp.text
    assert str(env) not in resp.text
    assert "bridge.json" not in resp.text


def test_security_headers_on_api(client):
    resp = client.get("/api/health")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert "content-security-policy" in resp.headers
    assert resp.headers["cache-control"] == "no-store"


def test_unknown_api_route_uses_error_contract(client):
    resp = client.get("/api/no-existe")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"]
    assert body["error"]["details"] == {}
