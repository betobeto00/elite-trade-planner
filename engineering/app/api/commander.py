"""Endpoints de estado del comandante (journals e importación)."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Body

from app import schemas
from app.config import cloud_mode, default_journal_dir, effective_settings
from app.db import connection, ensure_db
from app.errors import ApiError
from app.services import commander
from app.sources import journals

router = APIRouter(prefix="/api", tags=["commander"])

MAX_IMPORT_BYTES = 2 * 1024 * 1024

JOURNALS_ERROR_CODES = {
    "JOURNAL_DIR_NOT_FOUND": 400,
    "JOURNAL_DIR_NOT_READABLE": 400,
    "NO_JOURNAL_DATA": 422,
    "INVALID_EVENT": 422,
    "EMPTY_SNAPSHOT": 422,
}


def _import_payload_size(payload: Any) -> int:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return len(text.encode("utf-8"))


def _journals_api_error(exc: journals.JournalsError) -> ApiError:
    status_code = JOURNALS_ERROR_CODES.get(exc.code, 400)
    return ApiError(status_code, exc.code, exc.message, {})


@router.get("/commander/state")
def get_commander_state() -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        return {"snapshot": commander.latest_snapshot_payload(conn)}


@router.post("/commander/refresh", status_code=201)
def refresh_commander(
    request: schemas.CommanderRefreshRequest | None = None,
) -> dict[str, Any]:
    if cloud_mode():
        raise ApiError(
            400,
            "LOCAL_ONLY",
            "En la nube el estado se actualiza con engineering-sync o importando un snapshot",
            {},
        )
    ensure_db()
    with connection() as conn:
        override = request.journal_dir if request is not None else None
        if override is not None and not override.strip():
            message = "La carpeta de journals no existe"
            commander.record_journals_error(conn, "JOURNAL_DIR_NOT_FOUND", message)
            raise ApiError(400, "JOURNAL_DIR_NOT_FOUND", message, {})
        if override is not None:
            target = override
        else:
            settings = effective_settings(conn)
            target = settings.get("journal_dir") or str(default_journal_dir())
        try:
            data = journals.read_journals(target)
        except journals.JournalsError as exc:
            commander.record_journals_error(conn, exc.code, exc.message)
            raise _journals_api_error(exc) from exc
        commander.clear_journals_error(conn)
        snapshot_id = commander.insert_snapshot(
            conn,
            data,
            source="journals",
            journal_dir=data.journal_dir,
        )
        snapshot = commander.snapshot_payload(conn, snapshot_id)
    return {"snapshot": snapshot, "refreshed": True}


@router.post("/commander/import", status_code=201)
def import_commander(payload: Annotated[Any, Body(...)]) -> dict[str, Any]:
    ensure_db()
    if _import_payload_size(payload) > MAX_IMPORT_BYTES:
        raise ApiError(
            413,
            "PAYLOAD_TOO_LARGE",
            "El payload supera el máximo de 2 MB",
            {"max_bytes": MAX_IMPORT_BYTES},
        )
    try:
        data = journals.parse_import_payload(payload)
    except journals.JournalsError as exc:
        raise _journals_api_error(exc) from exc
    with connection() as conn:
        snapshot_id = commander.insert_snapshot(
            conn,
            data,
            source="upload",
            journal_dir=None,
        )
        snapshot = commander.snapshot_payload(conn, snapshot_id)
    return {"snapshot": snapshot}


@router.get("/commander/materials")
def get_commander_materials() -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        snapshot_id = commander.latest_snapshot_id(conn)
        if snapshot_id is None:
            raise ApiError(
                404,
                "NO_SNAPSHOT",
                "No hay snapshot del comandante",
                {},
            )
        return commander.materials_payload(conn, snapshot_id)
