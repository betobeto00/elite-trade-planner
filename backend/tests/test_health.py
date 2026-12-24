"""Tests de Fase 0: salud, ajustes y generación de secretos locales."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.config import ensure_runtime_files, load_bridge, load_config
from app.main import app


def test_health_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("ETP_DATA_DIR", str(tmp_path))
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"


def test_runtime_files_and_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("ETP_DATA_DIR", str(tmp_path))
    paths = ensure_runtime_files()
    assert paths["config"].is_file()
    assert paths["bridge"].is_file()
    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "logs").is_dir()

    bridge = load_bridge()
    assert bridge["url"].startswith("http")
    assert len(bridge["token"]) == 64
    token_before = bridge["token"]
    assert load_bridge()["token"] == token_before

    config = load_config()
    assert config["port"] == 8787


def test_settings_never_exposes_token(tmp_path, monkeypatch):
    monkeypatch.setenv("ETP_DATA_DIR", str(tmp_path))
    ensure_runtime_files()
    token = load_bridge()["token"]
    client = TestClient(app)
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    assert token not in resp.text
    assert "token" not in json.dumps(resp.json()).lower()


def test_bridge_status_hides_token(tmp_path, monkeypatch):
    monkeypatch.setenv("ETP_DATA_DIR", str(tmp_path))
    ensure_runtime_files()
    token = load_bridge()["token"]
    client = TestClient(app)
    resp = client.get("/api/bridge/status")
    assert resp.status_code == 200
    assert token not in resp.text
