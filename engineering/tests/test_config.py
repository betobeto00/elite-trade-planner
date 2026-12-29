from __future__ import annotations

import os
from pathlib import Path

from app.config import (
    DEFAULT_PORT,
    PORT_ENV,
    RUNTIME_ENV,
    effective_port,
    ensure_runtime_files,
    load_config,
)


def test_config_defaults_and_port_env(runtime_home: Path) -> None:
    paths = ensure_runtime_files()
    assert paths["root"] == runtime_home
    config = load_config()
    assert config["port"] == DEFAULT_PORT
    assert config["include_colonia_default"] is False
    assert effective_port() == DEFAULT_PORT

    os.environ[PORT_ENV] = "9001"
    try:
        assert effective_port() == 9001
    finally:
        del os.environ[PORT_ENV]

    os.environ[PORT_ENV] = "not-a-port"
    try:
        assert effective_port() == DEFAULT_PORT
    finally:
        del os.environ[PORT_ENV]

    assert RUNTIME_ENV == "ETP_ENGINEERING_HOME"
