"""Rutas de runtime, config.json inicial y precedencia de ajustes."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

APP_NAME = "EliteTradePlanner"
MODULE_DIR = "engineering"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8788
RUNTIME_ENV = "ETP_ENGINEERING_HOME"
PORT_ENV = "ETP_ENGINEERING_PORT"
CLOUD_MODE_ENV = "ETP_CLOUD_MODE"

EDITABLE_SETTINGS = ("journal_dir", "include_colonia_default")


def cloud_mode() -> bool:
    value = os.environ.get(CLOUD_MODE_ENV, "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def env_value(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return None
    text = value.strip()
    return text or None

_init_lock = threading.Lock()


def default_journal_dir() -> Path:
    userprofile = os.environ.get("USERPROFILE")
    base = Path(userprofile) if userprofile else Path.home()
    return base / "Saved Games" / "Frontier Developments" / "Elite Dangerous"


def default_config() -> dict[str, Any]:
    return {
        "port": DEFAULT_PORT,
        "journal_dir": str(default_journal_dir()),
        "include_colonia_default": False,
    }


def runtime_root() -> Path:
    override = os.environ.get(RUNTIME_ENV)
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / APP_NAME / MODULE_DIR


def _create_exclusive(path: Path, text: str) -> None:
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def ensure_runtime_files() -> dict[str, Path]:
    root = runtime_root()
    logs = root / "logs"
    root.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    config_path = root / "config.json"
    if not config_path.exists():
        with _init_lock:
            if not config_path.exists():
                text = json.dumps(default_config(), indent=2, ensure_ascii=False) + "\n"
                _create_exclusive(config_path, text)
    return {
        "root": root,
        "config": config_path,
        "logs": logs,
        "db": root / "engineering.db",
    }


def _clean_config(raw: Any) -> dict[str, Any]:
    merged = default_config()
    if not isinstance(raw, dict):
        return merged
    port = raw.get("port")
    if isinstance(port, int) and not isinstance(port, bool) and 1 <= port <= 65535:
        merged["port"] = port
    journal_dir = raw.get("journal_dir")
    if journal_dir is None or isinstance(journal_dir, str):
        merged["journal_dir"] = journal_dir
    include_colonia = raw.get("include_colonia_default")
    if isinstance(include_colonia, bool):
        merged["include_colonia_default"] = include_colonia
    return merged


def load_config() -> dict[str, Any]:
    path = ensure_runtime_files()["config"]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    return _clean_config(raw)


def effective_port() -> int:
    candidates = [os.environ.get(PORT_ENV)]
    if cloud_mode():
        candidates.append(os.environ.get("PORT"))
    for raw in candidates:
        if not raw:
            continue
        try:
            port = int(raw)
        except ValueError:
            port = 0
        if 1 <= port <= 65535:
            return port
    return int(load_config()["port"])


def effective_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    """Precedencia: tabla settings > config.json > defaults del código."""
    config = load_config()
    settings: dict[str, Any] = {
        "journal_dir": config.get("journal_dir"),
        "include_colonia_default": bool(config.get("include_colonia_default", False)),
    }
    try:
        rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
    except Exception:
        return settings
    for row in rows:
        key = row[0]
        if key not in EDITABLE_SETTINGS:
            continue
        try:
            value = json.loads(row[1])
        except (TypeError, ValueError):
            continue
        if key == "journal_dir" and (value is None or isinstance(value, str)):
            settings[key] = value
        elif key == "include_colonia_default" and isinstance(value, bool):
            settings[key] = value
    return settings


def journal_dir_info(journal_dir: str | None) -> dict[str, Any]:
    if journal_dir:
        path = Path(journal_dir).expanduser()
        configured = True
    else:
        path = default_journal_dir()
        configured = False
    readable = False
    if configured:
        try:
            readable = path.is_dir() and os.access(path, os.R_OK)
        except OSError:
            readable = False
    return {"path": str(path), "configured": configured, "readable": readable}
