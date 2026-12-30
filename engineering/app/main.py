"""Servicio FastAPI local de la Guía de Ingeniería (127.0.0.1:8788)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import VERSION
from app.api import auth as auth_api
from app.api import builds, catalog, commander, health, plan, settings
from app.api import sync as sync_api
from app.auth import require_user
from app.catalog_loader import CatalogLoadError, ensure_catalog_loaded
from app.config import DEFAULT_HOST, effective_port, env_value
from app.db import ensure_db
from app.errors import ApiError
from app.security import SecurityMiddleware, reset_rate_limiter, setup_logging

logger = logging.getLogger("etp.engineering.main")

FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
DEV_CORS_ORIGINS = ["http://127.0.0.1:5173"]

HTTP_CODES = {
    400: "INVALID_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    422: "VALIDATION_ERROR",
    500: "INTERNAL_ERROR",
}
HTTP_MESSAGES = {
    400: "Solicitud inválida",
    401: "No autorizado",
    403: "Acceso denegado",
    404: "Recurso no encontrado",
    405: "Método no permitido",
    409: "Conflicto",
    413: "El cuerpo de la solicitud es demasiado grande",
    429: "Demasiadas solicitudes",
    422: "Solicitud inválida",
    500: "Error interno del servidor",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    reset_rate_limiter()
    ensure_db()
    try:
        ensure_catalog_loaded()
    except CatalogLoadError:
        logger.exception("No se pudo cargar el catálogo empaquetado al arrancar")
    logger.info("Guía de Ingeniería iniciada (versión %s)", VERSION)
    try:
        yield
    finally:
        logger.info("Guía de Ingeniería detenida")


app = FastAPI(
    title="Elite Trade Planner — Guía de Ingeniería",
    version=VERSION,
    lifespan=lifespan,
)

def _cors_origins() -> list[str]:
    origins = list(DEV_CORS_ORIGINS)
    raw = env_value("ALLOWED_ORIGINS")
    if raw:
        origins.extend(origin.strip() for origin in raw.split(",") if origin.strip())
    return origins


app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "PUT", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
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
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Solicitud inválida",
                "details": {"errors": details},
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(_: Request, __: Exception) -> JSONResponse:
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


app.include_router(health.router)
app.include_router(auth_api.router)
app.include_router(sync_api.router)
for protected_router in (
    catalog.router,
    builds.router,
    plan.router,
    commander.router,
    settings.router,
):
    app.include_router(protected_router, dependencies=[Depends(require_user)])


if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
else:

    @app.get("/", include_in_schema=False)
    def index() -> JSONResponse:
        return JSONResponse(
            {
                "name": "Elite Trade Planner — Guía de Ingeniería",
                "version": VERSION,
                "status": "ok",
                "message": (
                    "Frontend no compilado. Ejecuta 'npm run build' en engineering/frontend/ "
                    "o usa Vite en :5173."
                ),
                "health": "/api/health",
            }
        )


def run() -> None:
    import uvicorn

    uvicorn.run(app, host=DEFAULT_HOST, port=effective_port(), log_level="info")


if __name__ == "__main__":
    run()
