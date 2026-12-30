from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import db


def test_rate_limit_returns_429_with_retry_after(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ETP_RATE_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("ETP_RATE_LIMIT_HEAVY_PER_MINUTE", "1")

    assert client.get("/api/materials").status_code == 200
    assert client.get("/api/materials").status_code == 200
    blocked = client.get("/api/materials")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["retry-after"]) >= 1

    # Otro cliente (IP reenviada) y otro bucket siguen disponibles.
    other = client.get("/api/materials", headers={"X-Forwarded-For": "203.0.113.9"})
    assert other.status_code == 200

    # El bucket pesado tiene su propio límite, aunque el general esté agotado.
    assert client.post("/api/catalog/refresh", json={}).status_code == 200
    assert client.post("/api/catalog/refresh", json={}).status_code == 429


def test_rate_limit_can_be_disabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ETP_RATE_LIMIT_ENABLED", "0")
    monkeypatch.setenv("ETP_RATE_LIMIT_PER_MINUTE", "1")
    for _ in range(3):
        assert client.get("/api/materials").status_code == 200


def test_catalog_cache_etag_and_security_headers(client: TestClient) -> None:
    response = client.get("/api/materials")
    assert response.status_code == 200
    etag = response.headers["etag"]
    assert etag.startswith('"')
    assert response.headers["cache-control"] == "private, max-age=60"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" in response.headers
    assert float(response.headers["x-response-time-ms"]) >= 0
    assert response.headers.get("content-encoding") == "gzip"

    not_modified = client.get("/api/materials", headers={"If-None-Match": etag})
    assert not_modified.status_code == 304
    assert not_modified.content == b""

    engineers = client.get("/api/engineers")
    assert engineers.status_code == 200
    assert engineers.headers["cache-control"] == "private, max-age=60"
    assert "etag" in engineers.headers


def test_e9_indexes_are_applied(client: TestClient) -> None:
    with db.connection() as conn:
        names = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
    assert {
        "idx_bp_eng_blueprint",
        "idx_exp_eng_experimental",
        "idx_eng_req_engineer",
        "idx_materials_kind_key",
        "idx_snapshot_engineers",
        "idx_snapshot_loadout",
        "idx_plan_runs_build",
    } <= names


def test_startup_reloads_catalog_when_seed_hash_changes(client: TestClient) -> None:
    from app.catalog_loader import ensure_catalog_loaded

    with db.connection() as conn:
        conn.execute(
            "UPDATE meta SET value = 'seed-anterior' WHERE key = 'catalog_sha256'"
        )
        conn.commit()

    assert ensure_catalog_loaded() is True
    health = client.get("/api/health").json()
    assert health["catalog"] == {
        "loaded": True,
        "blueprints": 194,
        "engineers": 34,
        "materials": 339,
    }
    assert ensure_catalog_loaded() is False
