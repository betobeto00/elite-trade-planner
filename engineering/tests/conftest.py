from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import RUNTIME_ENV
from app.main import app


@pytest.fixture
def runtime_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    home = tmp_path / "runtime"
    monkeypatch.setenv(RUNTIME_ENV, str(home))
    monkeypatch.delenv("ETP_ENGINEERING_PORT", raising=False)
    db.reset_initialization_cache()
    yield home
    for handler in list(logging.getLogger("etp.engineering").handlers):
        logging.getLogger("etp.engineering").removeHandler(handler)
        handler.close()
    db.reset_initialization_cache()


@pytest.fixture
def client(runtime_home: Path) -> Iterator[TestClient]:
    with TestClient(
        app,
        base_url="http://127.0.0.1:8788",
        client=("127.0.0.1", 50000),
    ) as test_client:
        yield test_client
