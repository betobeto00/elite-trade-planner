"""Pruebas offline de E7: auth Supabase, agente local, restricciones y RLS."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from app import auth, db
from app.api import catalog, commander
from app.errors import ApiError
from app.scripts import sync_agent
from app.security import _security_headers
from app.sources import journals

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "journals"
MIGRATION = ROOT / "migrations_postgres" / "001_init.sql"
USER_TABLES = (
    "builds",
    "build_modules",
    "commander_snapshots",
    "commander_materials",
    "commander_engineers",
    "commander_loadout_modules",
    "plan_runs",
    "settings",
)
CATALOG_TABLES = (
    "meta",
    "catalog_sources",
    "materials",
    "material_aliases",
    "engineers",
    "engineer_requirements",
    "engineer_referrals",
    "blueprints",
    "blueprint_grades",
    "blueprint_ingredients",
    "blueprint_engineers",
    "experimentals",
    "experimental_ingredients",
    "experimental_engineers",
    "module_mappings",
    "blueprint_aliases",
    "experimental_aliases",
)


class FakeResponse:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_: Any) -> bool:
        return False


def test_auth_config_local_and_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ETP_CLOUD_MODE", raising=False)
    assert auth.supabase_public_config() == {"mode": "local"}

    monkeypatch.setenv("ETP_CLOUD_MODE", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test")
    config = auth.supabase_public_config()
    assert config == {
        "mode": "cloud",
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": "anon-test",
    }
    assert "service_role" not in json.dumps(config)


def test_bearer_and_sync_token_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ETP_CLOUD_MODE", "1")
    monkeypatch.setenv("SYNC_TOKEN", "sync-secret")
    monkeypatch.setenv("SYNC_USER_ID", "00000000-0000-0000-0000-000000000001")
    assert auth._bearer("Bearer abc") == "abc"
    assert auth._bearer("bearer   abc") == "abc"
    assert auth._bearer("Basic abc") is None
    assert auth._bearer(None) is None
    assert auth.verify_sync_token("Bearer sync-secret") == "00000000-0000-0000-0000-000000000001"

    with pytest.raises(ApiError) as bad:
        auth.verify_sync_token("Bearer wrong")
    assert bad.value.status_code == 401
    with pytest.raises(ApiError) as missing:
        auth.verify_sync_token(None)
    assert missing.value.status_code == 401

    monkeypatch.delenv("SYNC_USER_ID")
    with pytest.raises(ApiError) as unconfigured:
        auth.verify_sync_token("Bearer sync-secret")
    assert unconfigured.value.status_code == 503
    assert unconfigured.value.code == "SYNC_NOT_CONFIGURED"


def test_sync_token_endpoint_is_cloud_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ETP_CLOUD_MODE", raising=False)
    with pytest.raises(ApiError) as err:
        auth.verify_sync_token("Bearer anything")
    assert err.value.status_code == 400
    assert err.value.code == "LOCAL_ONLY"


def test_cloud_restrictions_on_local_controls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ETP_CLOUD_MODE", "1")
    with pytest.raises(ApiError) as refresh:
        commander.refresh_commander(None)
    assert refresh.value.status_code == 400
    assert refresh.value.code == "LOCAL_ONLY"
    with pytest.raises(ApiError) as catalog_refresh:
        catalog.refresh_catalog(None)
    assert catalog_refresh.value.status_code == 400
    assert catalog_refresh.value.code == "LOCAL_ONLY"


def test_verify_supabase_token_calls_auth_user_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ETP_CLOUD_MODE", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test")
    captured: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: int = 10) -> FakeResponse:
        captured["url"] = request.full_url
        captured["headers"] = {k.lower(): v for k, v in request.header_items()}
        captured["timeout"] = timeout
        return FakeResponse({"id": "user-123", "email": "pilot@example.com"})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    user = auth.verify_supabase_token("jwt-token")
    assert user == {"id": "user-123", "email": "pilot@example.com"}
    assert captured["url"] == "https://example.supabase.co/auth/v1/user"
    assert captured["headers"]["apikey"] == "anon-test"
    assert captured["headers"]["authorization"] == "Bearer jwt-token"


def test_verify_supabase_token_rejects_invalid_and_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ETP_CLOUD_MODE", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test")

    def unauthorized(*_: Any, **__: Any) -> FakeResponse:
        raise urllib.error.HTTPError(
            "https://example.supabase.co/auth/v1/user", 401, "Unauthorized", {}, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", unauthorized)
    with pytest.raises(ApiError) as err:
        auth.verify_supabase_token("bad")
    assert err.value.status_code == 401
    assert err.value.code == "UNAUTHORIZED"

    def unavailable(*_: Any, **__: Any) -> FakeResponse:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", unavailable)
    with pytest.raises(ApiError) as err2:
        auth.verify_supabase_token("token")
    assert err2.value.status_code == 503
    assert err2.value.code == "AUTH_UNAVAILABLE"

    monkeypatch.delenv("SUPABASE_ANON_KEY")
    with pytest.raises(ApiError) as err3:
        auth.verify_supabase_token("token")
    assert err3.value.status_code == 503
    assert err3.value.code == "AUTH_NOT_CONFIGURED"


def test_security_headers_csp_allows_supabase_only_in_cloud(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ETP_CLOUD_MODE", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    local_csp = dict(_security_headers())[b"content-security-policy"].decode()
    assert "connect-src 'self';" in local_csp

    monkeypatch.setenv("ETP_CLOUD_MODE", "1")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    cloud_csp = dict(_security_headers())[b"content-security-policy"].decode()
    assert "connect-src 'self' https://example.supabase.co;" in cloud_csp
    headers = dict(_security_headers())
    assert headers[b"x-frame-options"] == b"DENY"
    assert headers[b"x-content-type-options"] == b"nosniff"


def test_journals_payload_roundtrip_from_fixture() -> None:
    data = journals.read_journals(str(FIXTURE_DIR))
    payload = journals.to_import_payload(data)
    assert set(payload) >= {"materials", "engineer_progress"}
    parsed = journals.parse_import_payload(payload)
    assert data.materials is not None and parsed.materials is not None
    assert {key: item.count for key, item in parsed.materials.items()} == {
        key: item.count for key, item in data.materials.items()
    }
    assert set(parsed.engineers) == set(data.engineers)
    for ed_id, state in data.engineers.items():
        assert parsed.engineers[ed_id].status == state.status
        assert parsed.engineers[ed_id].rank == state.rank
    if data.loadout is not None:
        assert parsed.loadout is not None
        assert parsed.loadout.ship_type == data.loadout.ship_type
        assert [m.slot for m in parsed.loadout.modules] == [
            m.slot for m in data.loadout.modules
        ]


def test_sync_agent_build_and_post_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = sync_agent.build_synced_payload(str(FIXTURE_DIR))
    assert "materials" in payload and "engineer_progress" in payload
    captured: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: int = 30) -> FakeResponse:
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["headers"] = {k.lower(): v for k, v in request.header_items()}
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse({"synced": True, "snapshot": {"id": 7}})

    monkeypatch.setattr(sync_agent.urllib.request, "urlopen", fake_urlopen)
    result = sync_agent.post_snapshot("https://cloud.example/", "sync-secret", payload)
    assert result == {"synced": True, "snapshot": {"id": 7}}
    assert captured["url"] == "https://cloud.example/api/sync/commander"
    assert captured["method"] == "POST"
    assert captured["headers"]["authorization"] == "Bearer sync-secret"
    assert captured["headers"]["content-type"] == "application/json"
    assert captured["body"] == payload


def test_sync_agent_cli_requires_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ETP_SYNC_TOKEN", raising=False)
    assert sync_agent.main([]) == 2
    captured = capsys.readouterr()
    assert "ETP_SYNC_TOKEN" in captured.err


def test_postgres_migration_declares_rls_for_user_tables() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")
    assert sql.count("ENABLE ROW LEVEL SECURITY") == len(USER_TABLES) + len(CATALOG_TABLES)
    for table in USER_TABLES:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in sql
        assert f"CREATE POLICY {table}_user_isolation ON {table} FOR ALL TO authenticated" in sql
        assert "USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid());" in sql
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql
    assert sql.count("user_id uuid NOT NULL DEFAULT auth.uid()") >= len(USER_TABLES)
    for table in CATALOG_TABLES:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;" in sql
        policy = f"CREATE POLICY {table}_read ON {table} FOR SELECT TO authenticated USING (true);"
        assert policy in sql
    assert "GRANT SELECT ON TABLE" in sql
    assert "TO authenticated;" in sql
    assert "GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role;" in sql
    assert "anon" not in sql.split("-- RLS de catálogo")[0].replace("anonymous", "")
    assert "DROP POLICY" not in sql


def test_db_context_user_can_be_set_and_cleared(monkeypatch: pytest.MonkeyPatch) -> None:
    assert db.current_user_id() is None
    db.set_current_user("user-1")
    try:
        assert db.current_user_id() == "user-1"
    finally:
        db.reset_current_user()
    assert db.current_user_id() is None
