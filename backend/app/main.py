"""Backend local FastAPI — Fase 0: salud, configuración y frontend estático."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import ensure_runtime_files, load_bridge, load_config

VERSION = "0.1.0"

app = FastAPI(title="Elite Trade Planner — Union Cosmos", version=VERSION)

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@app.get("/api/health")
def health() -> dict[str, object]:
    """Salud básica sin tocar APIs externas."""
    paths = ensure_runtime_files()
    config = load_config()
    return {
        "status": "ok",
        "version": VERSION,
        "db": "not_initialized",
        "config_file": str(paths["config"]),
        "bridge_file": str(paths["bridge"]),
        "bridge_configured": paths["bridge"].exists(),
        "port": config["port"],
        "edmc_bridge": {"last_event_at": None, "connected": False},
        "spansh": {"last_sync_at": None, "last_error": None},
    }


@app.get("/api/settings")
def settings() -> dict[str, object]:
    """Ajustes no secretos (nunca token ni claves)."""
    config = load_config()
    return {
        "defaults": {
            "search_radius_ly": config["search_radius_ly"],
            "max_price_age_days": config["max_price_age_days"],
            "loop_size": config["loop_size"],
            "max_candidates": config["max_candidates"],
            "top": config["top"],
        },
        "spansh": {
            "min_interval_seconds": config["spansh_min_interval_seconds"],
            "market_cache_ttl_hours": config["market_cache_ttl_hours"],
        },
    }


@app.get("/api/bridge/status")
def bridge_status() -> dict[str, object]:
    """Estado del puente sin revelar el token."""
    bridge = load_bridge()
    return {"configured": True, "url": bridge["url"], "connected": False, "last_event_at": None}


if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
else:

    @app.get("/", include_in_schema=False)
    def index() -> JSONResponse:
        """Informe de estado si el frontend aún no está compilado."""
        return JSONResponse(
            {
                "name": "Elite Trade Planner — Union Cosmos",
                "version": VERSION,
                "status": "ok",
                "message": (
                    "Frontend no compilado. Ejecuta 'npm run build' en frontend/ "
                    "o usa Vite en :5173."
                ),
                "health": "/api/health",
            }
        )
