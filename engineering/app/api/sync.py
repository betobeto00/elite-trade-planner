"""Endpoint de sincronización de estado del comandante desde el agente local."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Body, Header

from app.api.commander import MAX_IMPORT_BYTES, _journals_api_error
from app.auth import verify_sync_token
from app.db import connection, ensure_db, reset_current_user, set_current_user
from app.errors import ApiError
from app.services import commander
from app.sources import journals

router = APIRouter(prefix="/api", tags=["sync"])


def _payload_size(payload: Any) -> int:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return len(text.encode("utf-8"))


@router.post("/sync/commander", status_code=201)
def sync_commander(
    payload: Annotated[Any, Body(...)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    user_id = verify_sync_token(authorization)
    if _payload_size(payload) > MAX_IMPORT_BYTES:
        raise ApiError(
            413,
            "PAYLOAD_TOO_LARGE",
            "El payload supera el máximo de 2 MB",
            {"max_bytes": MAX_IMPORT_BYTES},
        )
    ensure_db()
    try:
        data = journals.parse_import_payload(payload)
    except journals.JournalsError as exc:
        raise _journals_api_error(exc) from exc
    set_current_user(user_id)
    try:
        with connection() as conn:
            snapshot_id = commander.insert_snapshot(
                conn,
                data,
                source="api",
                journal_dir=None,
            )
            snapshot = commander.snapshot_payload(conn, snapshot_id)
    finally:
        reset_current_user()
    return {"snapshot": snapshot, "synced": True}
