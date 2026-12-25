"""Diagnóstico local para soporte: contadores, últimos trabajos y log redactado."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import APIRouter

from app import VERSION
from app.db import connection, db_path, ensure_db
from app.security import tail_log_lines

router = APIRouter(prefix="/api", tags=["diagnostics"])

_TABLES = ("systems", "stations", "markets", "ingest_events", "jobs", "sync_runs")


def _json_or_none(value: str | None) -> Any:
    if value is None:
        return None
    try:
        return json.loads(value)
    except ValueError:
        return None


@router.get("/diagnostics")
def get_diagnostics() -> dict[str, Any]:
    """Resumen de soporte sin secretos, tokens ni rutas de archivos."""
    result: dict[str, Any] = {
        "version": VERSION,
        "db": {"status": "ok", "schema_version": None, "size_bytes": None},
        "counts": {table: 0 for table in _TABLES},
        "last_sync_runs": [],
        "last_jobs": [],
        "ingest": {"total": 0, "last_event_at": None},
        "logs": {"available": False, "lines": []},
    }
    try:
        ensure_db()
        with connection() as conn:
            row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
            result["db"]["schema_version"] = row["v"] if row else None
            try:
                result["db"]["size_bytes"] = db_path().stat().st_size
            except OSError:
                result["db"]["size_bytes"] = None
            for table in _TABLES:
                count_row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
                result["counts"][table] = int(count_row["n"]) if count_row else 0

            sync_rows = conn.execute(
                "SELECT id, kind, status, started_at, finished_at, counts_json, error"
                " FROM sync_runs ORDER BY id DESC LIMIT 5"
            ).fetchall()
            result["last_sync_runs"] = [
                {
                    "id": r["id"],
                    "kind": r["kind"],
                    "status": r["status"],
                    "started_at": r["started_at"],
                    "finished_at": r["finished_at"],
                    "counts": _json_or_none(r["counts_json"]),
                    "error": r["error"],
                }
                for r in sync_rows
            ]

            job_rows = conn.execute(
                "SELECT id, kind, status, created_at, finished_at, error"
                " FROM jobs ORDER BY created_at DESC LIMIT 5"
            ).fetchall()
            result["last_jobs"] = [
                {
                    "id": r["id"],
                    "kind": r["kind"],
                    "status": r["status"],
                    "created_at": r["created_at"],
                    "finished_at": r["finished_at"],
                    "error": r["error"],
                }
                for r in job_rows
            ]

            ingest_row = conn.execute(
                "SELECT COUNT(*) AS n, MAX(received_at) AS last FROM ingest_events"
            ).fetchone()
            if ingest_row:
                result["ingest"] = {
                    "total": int(ingest_row["n"]),
                    "last_event_at": ingest_row["last"],
                }
    except sqlite3.Error:
        result["db"]["status"] = "error"

    lines = tail_log_lines(30)
    result["logs"] = {"available": bool(lines), "lines": lines}
    return result
