"""Fixtures de tests: entorno temporal aislado, sin red y sin secretos reales."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import load_bridge
from app.db import reset_initialization_cache
from app.main import app


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("ETP_DATA_DIR", str(tmp_path))
    reset_initialization_cache()
    yield tmp_path
    reset_initialization_cache()


@pytest.fixture
def client(env):
    with TestClient(
        app,
        base_url="http://127.0.0.1:8787",
        client=("127.0.0.1", 51000),
    ) as test_client:
        yield test_client


@pytest.fixture
def token(env):
    return load_bridge()["token"]
