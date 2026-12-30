from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import db
from app.main import FRONTEND_DIST, app


def test_health_creates_runtime_and_reports_loaded_catalog(
    client: TestClient, runtime_home: Path
) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "engineering-guide"
    assert body["version"] == "0.1.0"
    assert body["db"] == "ok"
    assert body["catalog"] == {
        "loaded": True,
        "blueprints": 160,
        "engineers": 25,
        "materials": 139,
    }
    assert set(body["journal_dir"]) == {"path", "configured", "readable"}
    assert body["journal_dir"]["configured"] is True

    assert (runtime_home / "engineering.db").is_file()
    assert (runtime_home / "logs").is_dir()
    config = json.loads((runtime_home / "config.json").read_text(encoding="utf-8"))
    assert config["port"] == 8788
    assert config["include_colonia_default"] is False
    assert isinstance(config["journal_dir"], str) and config["journal_dir"]

    with db.connection() as conn:
        schema_version = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        assert schema_version is not None and schema_version[0] == "1"
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    for expected in (
        "meta",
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
        "commander_snapshots",
        "commander_materials",
        "commander_engineers",
        "commander_loadout_modules",
        "builds",
        "build_modules",
        "plan_runs",
        "settings",
    ):
        assert expected in tables

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_diagnostics_reports_counts_and_effective_settings(
    client: TestClient, runtime_home: Path
) -> None:
    journal_dir = runtime_home / "journals"
    journal_dir.mkdir()
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO settings(key, value_json) VALUES (?, ?)",
            ("journal_dir", json.dumps(str(journal_dir))),
        )
        conn.execute(
            "INSERT INTO settings(key, value_json) VALUES (?, ?)",
            ("include_colonia_default", "true"),
        )
        conn.commit()

    health = client.get("/api/health").json()
    assert health["catalog"] == {
        "loaded": True,
        "blueprints": 160,
        "engineers": 25,
        "materials": 139,
    }
    assert health["journal_dir"] == {
        "path": str(journal_dir),
        "configured": True,
        "readable": True,
    }

    response = client.get("/api/diagnostics")
    assert response.status_code == 200
    body = response.json()
    assert body["db"] == {"status": "ok", "schema_version": "1"}
    assert body["counts"]["materials"] == 139
    assert body["counts"]["builds"] == 0
    assert body["counts"]["snapshots"] == 0
    assert body["catalog"]["loaded"] is True
    assert body["catalog"]["warnings"] == []
    assert body["journals"]["journal_dir"]["readable"] is True
    assert body["settings"] == {
        "journal_dir": str(journal_dir),
        "include_colonia_default": True,
    }


def test_settings_precedence_over_config_json(client: TestClient, runtime_home: Path) -> None:
    config_path = runtime_home / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    from_config = runtime_home / "from_config"
    from_settings = runtime_home / "from_settings"
    from_config.mkdir()
    from_settings.mkdir()
    config["journal_dir"] = str(from_config)
    config["include_colonia_default"] = True
    config_path.write_text(json.dumps(config), encoding="utf-8")

    body = client.get("/api/health").json()
    assert body["journal_dir"]["path"] == str(from_config)
    assert body["journal_dir"]["readable"] is True
    diagnostics = client.get("/api/diagnostics").json()
    assert diagnostics["settings"] == {
        "journal_dir": str(from_config),
        "include_colonia_default": True,
    }

    with db.connection() as conn:
        conn.execute(
            "INSERT INTO settings(key, value_json) VALUES (?, ?)",
            ("journal_dir", json.dumps(str(from_settings))),
        )
        conn.commit()
    body = client.get("/api/health").json()
    assert body["journal_dir"]["path"] == str(from_settings)
    assert client.get("/api/diagnostics").json()["settings"]["journal_dir"] == str(from_settings)


def test_rejects_non_loopback_client_and_untrusted_host(runtime_home: Path) -> None:
    with TestClient(
        app,
        base_url="http://127.0.0.1:8788",
        client=("10.20.30.40", 50000),
    ) as remote_client:
        response = remote_client.get("/api/health")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"

    with TestClient(
        app,
        base_url="http://evil.example",
        client=("127.0.0.1", 50000),
    ) as evil_client:
        response = evil_client.get("/api/health")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "INVALID_HOST"


def test_unknown_api_route_uses_uniform_error(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "NOT_FOUND", "message": "Recurso no encontrado", "details": {}}
    }


def test_root_serves_frontend_or_status_fallback(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    if (FRONTEND_DIST / "index.html").is_file():
        assert "text/html" in response.headers["content-type"]
        assert "Guía de Ingeniería" in response.text
        assert response.headers["cache-control"] == "no-cache"
    else:
        assert response.json()["health"] == "/api/health"


def test_frontend_assets_are_immutable(client: TestClient) -> None:
    assets_dir = FRONTEND_DIST / "assets"
    if not assets_dir.is_dir():
        return
    asset = next(iter(sorted(path for path in assets_dir.iterdir() if path.is_file())), None)
    if asset is None:
        return
    response = client.get(f"/assets/{asset.name}")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
