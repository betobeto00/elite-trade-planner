"""Configuración local y secretos de runtime (fuera del repositorio)."""

from __future__ import annotations

import json
import math
import os
import secrets
import threading
from pathlib import Path
from typing import Any

APP_NAME = "EliteTradePlanner"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_BRIDGE_URL = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"

DEFAULT_CONFIG: dict[str, Any] = {
    "port": DEFAULT_PORT,
    "spansh_min_interval_seconds": 1.0,
    "spansh_job_poll_seconds": 2.0,
    "market_cache_ttl_hours": 6,
    "search_radius_ly": 100,
    "max_price_age_days": 30,
    "loop_size": 2,
    "top": 5,
    "max_candidates": 5,
    "allow_planetary": True,
    "allow_player_owned": False,
    "allow_restricted_access": False,
    "allow_permit_systems": False,
    "allow_prohibited": False,
    "requires_large_pad": False,
    "max_distance_to_arrival_ls": None,
    "min_supply": 1,
    "min_demand": 1,
    "max_danger": None,
}

# Claves por grupo que PUT /api/settings puede modificar.
EDITABLE_KEYS: dict[str, set[str]] = {
    "defaults": {
        "search_radius_ly",
        "max_price_age_days",
        "loop_size",
        "top",
        "max_candidates",
        "allow_planetary",
        "allow_player_owned",
        "allow_restricted_access",
        "allow_permit_systems",
        "allow_prohibited",
        "requires_large_pad",
        "max_distance_to_arrival_ls",
        "min_supply",
        "min_demand",
        "max_danger",
    },
    "spansh": {
        "min_interval_seconds",
        "market_cache_ttl_hours",
        "job_poll_seconds",
    },
}

# Mapa nombre público -> clave interna de config.json.
PUBLIC_TO_INTERNAL: dict[str, dict[str, str]] = {
    "defaults": {key: key for key in EDITABLE_KEYS["defaults"]},
    "spansh": {
        "min_interval_seconds": "spansh_min_interval_seconds",
        "market_cache_ttl_hours": "market_cache_ttl_hours",
        "job_poll_seconds": "spansh_job_poll_seconds",
    },
}

_lock = threading.RLock()
_config_cache: dict[str, tuple[int, int, dict[str, Any]]] = {}
_bridge_cache: dict[str, tuple[int, int, dict[str, str]]] = {}


def data_dir() -> Path:
    """Directorio de datos: %LOCALAPPDATA%\\EliteTradePlanner (o override para tests)."""
    override = os.environ.get("ETP_DATA_DIR")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / APP_NAME


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _create_exclusive(path: Path, text: str) -> None:
    """Crea sin sobrescribir; si otro proceso/hilo ganó la carrera, conserva su archivo."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def ensure_runtime_files() -> dict[str, Path]:
    """Crea config.json y bridge.json si faltan. Devuelve las rutas."""
    root = data_dir()
    for sub in ("", "data", "logs"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    config_path = root / "config.json"
    if not config_path.exists():
        _create_exclusive(
            config_path, json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False) + "\n"
        )

    bridge_path = root / "bridge.json"
    if not bridge_path.exists():
        bridge = {
            "url": os.environ.get("ETP_BRIDGE_URL", f"http://{DEFAULT_HOST}:{DEFAULT_PORT}"),
            "token": secrets.token_hex(32),
        }
        _create_exclusive(bridge_path, json.dumps(bridge, indent=2) + "\n")

    return {
        "root": root,
        "config": config_path,
        "bridge": bridge_path,
        "db": root / "data" / "app.db",
        "logs": root / "logs",
    }


def _file_stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def load_config() -> dict[str, Any]:
    """Carga config.json combinada con defaults; cachea por mtime/tamaño."""
    paths = ensure_runtime_files()
    path = paths["config"]
    key = str(path)
    stamp = _file_stamp(path)
    with _lock:
        cached = _config_cache.get(key)
        if cached is not None and stamp is not None and cached[:2] == stamp:
            return dict(cached[2])
    raw: Any = {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    merged = dict(DEFAULT_CONFIG)
    if isinstance(raw, dict):
        for name, value in raw.items():
            if name in DEFAULT_CONFIG:
                merged[name] = value
    with _lock:
        if stamp is not None:
            _config_cache[key] = (stamp[0], stamp[1], dict(merged))
    return merged


def save_config(config: dict[str, Any]) -> None:
    """Escribe config.json de forma atómica e invalida la caché."""
    paths = ensure_runtime_files()
    path = paths["config"]
    clean = {name: config.get(name, default) for name, default in DEFAULT_CONFIG.items()}
    _atomic_write(path, json.dumps(clean, indent=2, ensure_ascii=False) + "\n")
    with _lock:
        _config_cache.pop(str(path), None)


def load_bridge() -> dict[str, str]:
    """Devuelve url y token de bridge.json (secreto local; no loguear)."""
    paths = ensure_runtime_files()
    path = paths["bridge"]
    key = str(path)
    stamp = _file_stamp(path)
    with _lock:
        cached = _bridge_cache.get(key)
        if cached is not None and stamp is not None and cached[:2] == stamp:
            return dict(cached[2])
    raw = json.loads(path.read_text(encoding="utf-8"))
    bridge = {"url": str(raw["url"]), "token": str(raw["token"])}
    with _lock:
        if stamp is not None:
            _bridge_cache[key] = (stamp[0], stamp[1], dict(bridge))
    return bridge


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _int_in_range(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (low <= value <= high):
        raise ValueError(f"{name} debe ser un entero entre {low} y {high}")
    return value


def _number_in_range(value: Any, name: str, low: float, high: float) -> float:
    if not _is_number(value) or not (low <= float(value) <= high):
        raise ValueError(f"{name} debe ser un número entre {low} y {high}")
    return float(value)


def _bool_value(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} debe ser booleano (true/false)")
    return value


def _optional_int(value: Any, name: str, low: int, high: int) -> int | None:
    if value is None:
        return None
    return _int_in_range(value, name, low, high)


def _optional_number(value: Any, name: str, low: float, high: float) -> float | None:
    if value is None:
        return None
    return _number_in_range(value, name, low, high)


def _validate_default(key: str, value: Any) -> Any:
    validators = {
        "search_radius_ly": lambda v: _int_in_range(v, key, 1, 1000),
        "max_price_age_days": lambda v: _optional_int(v, key, 0, 3650),
        "loop_size": lambda v: _int_in_range(v, key, 2, 5),
        "top": lambda v: _int_in_range(v, key, 1, 50),
        "max_candidates": lambda v: _int_in_range(v, key, 1, 20),
        "allow_planetary": lambda v: _bool_value(v, key),
        "allow_player_owned": lambda v: _bool_value(v, key),
        "allow_restricted_access": lambda v: _bool_value(v, key),
        "allow_permit_systems": lambda v: _bool_value(v, key),
        "allow_prohibited": lambda v: _bool_value(v, key),
        "requires_large_pad": lambda v: _bool_value(v, key),
        "max_distance_to_arrival_ls": lambda v: _optional_number(v, key, 0, 10_000_000),
        "min_supply": lambda v: _int_in_range(v, key, 1, 1_000_000_000),
        "min_demand": lambda v: _int_in_range(v, key, 1, 1_000_000_000),
        "max_danger": lambda v: _optional_int(v, key, 0, 100),
    }
    return validators[key](value)


def _validate_spansh(key: str, value: Any) -> Any:
    validators = {
        "min_interval_seconds": lambda v: _number_in_range(v, key, 0.5, 60.0),
        "market_cache_ttl_hours": lambda v: _number_in_range(v, key, 1.0, 168.0),
        "job_poll_seconds": lambda v: _number_in_range(v, key, 1.0, 60.0),
    }
    return validators[key](value)


def apply_settings_patch(packet: Any) -> dict[str, Any]:
    """Valida un parche {defaults:{...}, spansh:{...}}, lo guarda y devuelve la config nueva."""
    if not isinstance(packet, dict):
        raise ValueError("El cuerpo debe ser un objeto JSON con 'defaults' y/o 'spansh'")
    if not packet:
        raise ValueError("No hay ajustes para actualizar")
    unknown_groups = set(packet) - set(EDITABLE_KEYS)
    if unknown_groups:
        raise ValueError(f"Grupo de ajustes no permitido: {', '.join(sorted(unknown_groups))}")

    changes: dict[str, Any] = {}
    for group, values in packet.items():
        if not isinstance(values, dict):
            raise ValueError(f"'{group}' debe ser un objeto JSON")
        allowed = EDITABLE_KEYS[group]
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"Ajuste no permitido en '{group}': {', '.join(sorted(unknown))}")
        for public_key, raw_value in values.items():
            if group == "defaults":
                validated = _validate_default(public_key, raw_value)
            else:
                validated = _validate_spansh(public_key, raw_value)
            changes[PUBLIC_TO_INTERNAL[group][public_key]] = validated

    with _lock:
        config = load_config()
        config.update(changes)
        save_config(config)
        return load_config()


def public_settings(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Vista pública de ajustes (sin secretos)."""
    cfg = config if config is not None else load_config()
    return {
        "defaults": {
            "search_radius_ly": cfg["search_radius_ly"],
            "max_price_age_days": cfg["max_price_age_days"],
            "loop_size": cfg["loop_size"],
            "top": cfg["top"],
            "max_candidates": cfg["max_candidates"],
            "allow_planetary": cfg["allow_planetary"],
            "allow_player_owned": cfg["allow_player_owned"],
            "allow_restricted_access": cfg["allow_restricted_access"],
            "allow_permit_systems": cfg["allow_permit_systems"],
            "allow_prohibited": cfg["allow_prohibited"],
            "requires_large_pad": cfg["requires_large_pad"],
            "max_distance_to_arrival_ls": cfg["max_distance_to_arrival_ls"],
            "min_supply": cfg["min_supply"],
            "min_demand": cfg["min_demand"],
            "max_danger": cfg["max_danger"],
        },
        "spansh": {
            "min_interval_seconds": cfg["spansh_min_interval_seconds"],
            "market_cache_ttl_hours": cfg["market_cache_ttl_hours"],
            "job_poll_seconds": cfg["spansh_job_poll_seconds"],
        },
        "server": {"port": cfg["port"]},
    }
