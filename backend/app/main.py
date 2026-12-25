"""Backend local FastAPI: API en loopback, seguridad, DB y frontend estático."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import VERSION
from app.api import commander, diagnostics, ingest, routes, settings, stations, sync
from app.config import load_bridge
from app.db import connection, ensure_db
from app.errors import ApiError
from app.security import SecurityMiddleware, setup_logging
from app.services import jobs, universe
from app.sources.journals import journal_monitor

logger = logging.getLogger("etp.main")

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
DEV_CORS_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]

HTTP_CODES = {
    400: "INVALID_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    429: "RATE_LIMITED",
    501: "NOT_IMPLEMENTED",
    502: "UPSTREAM_ERROR",
}
HTTP_MESSAGES = {
    404: "Recurso no encontrado",
    405: "Método no permitido",
    413: "El cuerpo de la solicitud es demasiado grande",
    429: "Demasiadas solicitudes",
    501: "No implementado",
    502: "Error en el servicio externo",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    ensure_db()
    universe.recover_interrupted_syncs()
    jobs.recover_interrupted_jobs()
    journal_monitor.start()
    logger.info("Backend iniciado (versión %s)", VERSION)
    try:
        yield
    finally:
        journal_monitor.stop()
        logger.info("Backend detenido")


def _health() -> dict[str, Any]:
    db_status = "ok"
    spansh: dict[str, Any] = {"last_sync_at": None, "last_error": None}
    bridge = {"connected": False, "last_event_at": None, "outbox_pending": 0}
    try:
        ensure_db()
        with connection() as conn:
            conn.execute("SELECT 1").fetchone()
            run = conn.execute(
                "SELECT status, started_at, finished_at, error FROM sync_runs"
                " ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if run is not None:
                spansh["last_sync_at"] = run["finished_at"] or run["started_at"]
                spansh["last_error"] = run["error"] if run["status"] == "error" else None
        bridge = settings.bridge_status()
    except sqlite3.Error:
        logger.exception("Fallo de base de datos en /api/health")
        db_status = "error"
    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "version": VERSION,
        "db": db_status,
        "edmc_bridge": {
            "last_event_at": bridge["last_event_at"],
            "connected": bridge["connected"],
        },
        "spansh": spansh,
    }


app = FastAPI(title="Elite Trade Planner — Union Cosmos", version=VERSION, lifespan=lifespan)

# CORS solo para el origen exacto del frontend de desarrollo; producción es mismo origen.
app.add_middleware(
    CORSMiddleware,
    allow_origins=DEV_CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "PUT", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Bridge-Token"],
    max_age=600,
)
# Último middleware añadido = más externo: valida loopback/Host antes que nada.
app.add_middleware(SecurityMiddleware)


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_body())


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = HTTP_CODES.get(exc.status_code, "HTTP_ERROR")
    message = HTTP_MESSAGES.get(exc.status_code)
    if message is None:
        message = exc.detail if isinstance(exc.detail, str) and exc.detail else "Error HTTP"
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": code, "message": message, "details": {}}},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {
            "loc": [str(part) for part in item.get("loc", ())],
            "msg": item.get("msg", ""),
            "type": item.get("type", ""),
        }
        for item in exc.errors()[:20]
    ]
    return JSONResponse(
        status_code=400,
        content={
            "error": {
                "code": "INVALID_REQUEST",
                "message": "Solicitud inválida",
                "details": {"errors": details},
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Error interno no controlado")
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "Error interno del servidor",
                "details": {},
            }
        },
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    """Salud del backend y de SQLite; no llama a APIs externas."""
    return _health()


# Rutas de la API (siempre antes del montaje estático).
app.include_router(ingest.router)
app.include_router(commander.router)
app.include_router(settings.router)
app.include_router(sync.router)
app.include_router(stations.router)
app.include_router(routes.router)
app.include_router(diagnostics.router)


def _bridge_configured() -> bool:
    try:
        return bool(load_bridge().get("token"))
    except (OSError, ValueError, KeyError):
        return False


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
                "bridge_configured": _bridge_configured(),
                "message": (
                    "Frontend no compilado. Ejecuta 'npm run build' en frontend/ "
                    "o usa Vite en :5173."
                ),
                "health": "/api/health",
            }
        )
