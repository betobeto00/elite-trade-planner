"""Endpoints de salud y diagnóstico del prototipo de ingeniería."""

from __future__ import annotations

import logging
import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app import VERSION
from app.auth import require_user
from app.catalog_loader import catalog_status
from app.config import cloud_mode, effective_settings, journal_dir_info
from app.db import connection, ensure_db
from app.services.commander import journals_last_error

logger = logging.getLogger("etp.engineering.api.health")

router = APIRouter(prefix="/api", tags=["health"])


def _meta_value(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row is not None else None


def _count(conn: sqlite3.Connection, table: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    return int(row[0]) if row is not None else 0


def _catalog_loaded(conn: sqlite3.Connection, counts: dict[str, int]) -> bool:
    if _meta_value(conn, "catalog_version") is not None:
        return True
    return any(counts[key] > 0 for key in ("blueprints", "engineers", "materials"))


def _catalog_counts(conn: sqlite3.Connection) -> dict[str, Any]:
    counts = {
        "blueprints": _count(conn, "blueprints"),
        "engineers": _count(conn, "engineers"),
        "materials": _count(conn, "materials"),
    }
    return {"loaded": _catalog_loaded(conn, counts), **counts}


@router.get("/health")
def health() -> dict[str, Any]:
    db_status = "ok"
    catalog: dict[str, Any] = {
        "loaded": False,
        "blueprints": 0,
        "engineers": 0,
        "materials": 0,
    }
    journal_dir = journal_dir_info(None)
    if cloud_mode():
        journal_dir = {"path": None, "configured": False, "readable": False}
    try:
        ensure_db()
        with connection() as conn:
            conn.execute("SELECT 1").fetchone()
            catalog = _catalog_counts(conn)
            if not cloud_mode():
                settings = effective_settings(conn)
                journal_dir = journal_dir_info(settings.get("journal_dir"))
    except Exception:
        logger.exception("Fallo de base de datos en /api/health")
        db_status = "error"
    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "service": "engineering-guide",
        "version": VERSION,
        "db": db_status,
        "catalog": catalog,
        "journal_dir": journal_dir,
    }


@router.get("/diagnostics")
def diagnostics(
    _user: Annotated[dict[str, Any] | None, Depends(require_user)],
) -> dict[str, Any]:
    db_status = "ok"
    schema_version: str | None = None
    table_counts: dict[str, str] = {
        "builds": "builds",
        "snapshots": "commander_snapshots",
        "commander_materials": "commander_materials",
        "materials": "materials",
        "engineers": "engineers",
        "blueprints": "blueprints",
        "experimentals": "experimentals",
    }
    counts: dict[str, int] = {key: 0 for key in table_counts}
    catalog_version: str | None = None
    catalog_sha256: str | None = None
    catalog_warnings: list[str] = []
    catalog_loaded = False
    settings: dict[str, Any] = {}
    journal_dir = journal_dir_info(None)
    if cloud_mode():
        journal_dir = {"path": None, "configured": False, "readable": False}
    last_journals_error: dict[str, Any] | None = None
    try:
        ensure_db()
        with connection() as conn:
            conn.execute("SELECT 1").fetchone()
            schema_version = _meta_value(conn, "schema_version")
            for key, table in table_counts.items():
                counts[key] = _count(conn, table)
            status = catalog_status(conn)
            catalog_version = status["catalog_version"]
            catalog_sha256 = status["catalog_sha256"]
            catalog_warnings = status["warnings"]
            catalog_loaded = _catalog_loaded(conn, counts)
            settings = effective_settings(conn)
            if not cloud_mode():
                journal_dir = journal_dir_info(settings.get("journal_dir"))
                last_journals_error = journals_last_error(conn)
    except Exception:
        logger.exception("Fallo de base de datos en /api/diagnostics")
        db_status = "error"
    return {
        "service": "engineering-guide",
        "version": VERSION,
        "db": {"status": db_status, "schema_version": schema_version},
        "counts": counts,
        "catalog": {
            "loaded": catalog_loaded,
            "version": catalog_version,
            "sha256": catalog_sha256,
            "warnings": catalog_warnings,
        },
        "journals": {
            "last_error": last_journals_error,
            "journal_dir": journal_dir,
        },
        "settings": {
            "journal_dir": None if cloud_mode() else settings.get("journal_dir"),
            "include_colonia_default": settings.get("include_colonia_default", False),
        },
    }
