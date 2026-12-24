"""Configuración local y secretos de runtime (fuera del repositorio)."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any

APP_NAME = "EliteTradePlanner"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_BRIDGE_URL = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"

DEFAULT_CONFIG: dict[str, Any] = {
    "port": DEFAULT_PORT,
    "spansh_min_interval_seconds": 1.0,
    "market_cache_ttl_hours": 6,
    "search_radius_ly": 100,
    "max_price_age_days": 30,
    "loop_size": 2,
    "top": 5,
    "max_candidates": 5,
}


def data_dir() -> Path:
    """Directorio de datos: %LOCALAPPDATA%\\EliteTradePlanner (o override para tests)."""
    override = os.environ.get("ETP_DATA_DIR")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / APP_NAME


def ensure_runtime_files() -> dict[str, Path]:
    """Crea config.json y bridge.json si faltan. Devuelve las rutas."""
    root = data_dir()
    for sub in ("", "data", "logs"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    config_path = root / "config.json"
    if not config_path.exists():
        config_path.write_text(
            json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    bridge_path = root / "bridge.json"
    if not bridge_path.exists():
        bridge = {
            "url": os.environ.get("ETP_BRIDGE_URL", f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"),
            "token": secrets.token_hex(32),
        }
        bridge_path.write_text(json.dumps(bridge, indent=2) + "\n", encoding="utf-8")

    return {
        "root": root,
        "config": config_path,
        "bridge": bridge_path,
        "db": root / "data" / "app.db",
        "logs": root / "logs",
    }


def load_config() -> dict[str, Any]:
    """Carga config.json combinada con los valores por defecto."""
    ensure_runtime_files()
    path = data_dir() / "config.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    merged = dict(DEFAULT_CONFIG)
    if isinstance(raw, dict):
        merged.update(raw)
    return merged


def load_bridge() -> dict[str, str]:
    """Devuelve url y token de bridge.json (secreto local; no loguear)."""
    ensure_runtime_files()
    path = data_dir() / "bridge.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {"url": str(raw["url"]), "token": str(raw["token"])}
