"""Ingesta EDMC: autenticación por token, límites y dedupe en ingest_events."""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError

from app.db import connection, utc_now_iso
from app.errors import ApiError
from app.schemas import IngestBatch
from app.security import require_bridge_token
from app.services.commander import apply_event
from app.services.freshness import to_iso_utc

logger = logging.getLogger("etp.ingest")

MAX_INGEST_BYTES = 2 * 1024 * 1024
MAX_INGEST_EVENTS = 200

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


def _validation_details(error: ValidationError) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for item in error.errors(include_input=False, include_url=False)[:20]:
        details.append(
            {
                "loc": [str(part) for part in item.get("loc", ())],
                "msg": item.get("msg", ""),
                "type": item.get("type", ""),
            }
        )
    return details


@router.post(
    "/edmc",
    status_code=202,
    dependencies=[Depends(require_bridge_token)],
    summary="Ingesta de eventos del plugin EDMC",
)
async def ingest_edmc(request: Request) -> dict[str, Any]:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared = int(content_length)
        except ValueError as exc:
            raise ApiError(400, "INVALID_REQUEST", "Content-Length inválido") from exc
        if declared > MAX_INGEST_BYTES:
            raise ApiError(413, "PAYLOAD_TOO_LARGE", "El lote supera el máximo de 2 MB")

    raw = await request.body()
    if len(raw) > MAX_INGEST_BYTES:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", "El lote supera el máximo de 2 MB")
    if not raw:
        raise ApiError(400, "INVALID_REQUEST", "El cuerpo está vacío")

    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ApiError(400, "INVALID_REQUEST", "JSON inválido") from exc
    if not isinstance(payload, dict):
        raise ApiError(400, "INVALID_REQUEST", "El cuerpo debe ser un objeto JSON")

    events = payload.get("events")
    if not isinstance(events, list):
        raise ApiError(400, "INVALID_REQUEST", "El campo 'events' debe ser una lista")
    if len(events) > MAX_INGEST_EVENTS:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", "El lote supera el máximo de 200 eventos")

    try:
        batch = IngestBatch.model_validate(payload)
    except (ValidationError, RecursionError) as exc:
        if isinstance(exc, ValidationError):
            details = _validation_details(exc)
            raise ApiError(400, "INVALID_REQUEST", "Lote inválido", {"errors": details}) from exc
        raise ApiError(400, "INVALID_REQUEST", "Lote inválido") from exc

    batch_id = batch.batch_id or uuid.uuid4().hex
    received_at = utc_now_iso()
    accepted = 0
    duplicates = 0

    with connection() as conn:
        with conn:
            for event in batch.events:
                event_timestamp = to_iso_utc(event.event_timestamp) or event.event_timestamp
                payload_json = json.dumps(
                    event.model_dump(exclude_none=True),
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO ingest_events"
                    " (event_uid, commander, source, kind, event_type, event_timestamp,"
                    "  payload_json, received_at)"
                    " VALUES (?, ?, 'edmc', ?, ?, ?, ?, ?)",
                    (
                        event.event_uid,
                        batch.commander,
                        event.kind,
                        event.event_type,
                        event_timestamp,
                        payload_json,
                        received_at,
                    ),
                )
                if cursor.rowcount == 1:
                    accepted += 1
                    try:
                        apply_event(
                            conn,
                            commander=batch.commander,
                            source="edmc",
                            kind=event.kind,
                            event_type=event.event_type,
                            entry=event.entry,
                            summary=event.summary,
                            state=event.state,
                            event_timestamp=event_timestamp,
                            received_at=received_at,
                        )
                    except sqlite3.Error:
                        raise
                    except Exception:
                        logger.exception(
                            "No se pudo aplicar el evento %s a estado/mercado",
                            event.event_uid,
                        )
                else:
                    duplicates += 1

    logger.info(
        "Lote %s: aceptados=%s duplicados=%s", batch_id, accepted, duplicates
    )
    return {
        "batch_id": batch_id,
        "accepted": accepted,
        "duplicates": duplicates,
        "rejected": 0,
        "errors": [],
    }
