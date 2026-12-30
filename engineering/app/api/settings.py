"""Endpoints de ajustes locales efectivos."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from app import schemas
from app.config import cloud_mode, effective_port, effective_settings
from app.db import connection, ensure_db
from app.errors import ApiError

router = APIRouter(prefix="/api", tags=["settings"])


def _settings_payload(conn) -> dict[str, Any]:
    settings = effective_settings(conn)
    return {
        "journal_dir": None if cloud_mode() else settings.get("journal_dir"),
        "include_colonia_default": bool(
            settings.get("include_colonia_default", False)
        ),
        "port": effective_port(),
    }


def _validate_journal_dir(value: str) -> str:
    if not value.strip():
        raise ApiError(
            400,
            "JOURNAL_DIR_NOT_FOUND",
            "La carpeta de journals no existe",
            {},
        )
    path = Path(value).expanduser()
    try:
        is_dir = path.is_dir()
    except OSError:
        is_dir = False
    if not is_dir:
        raise ApiError(
            400,
            "JOURNAL_DIR_NOT_FOUND",
            "La carpeta de journals no existe",
            {},
        )
    try:
        if not os.access(path, os.R_OK):
            raise ApiError(
                400,
                "JOURNAL_DIR_NOT_READABLE",
                "La carpeta de journals no se puede leer",
                {},
            )
        with os.scandir(path):
            pass
    except PermissionError as exc:
        raise ApiError(
            400,
            "JOURNAL_DIR_NOT_READABLE",
            "La carpeta de journals no se puede leer",
            {},
        ) from exc
    except OSError as exc:
        raise ApiError(
            400,
            "JOURNAL_DIR_NOT_READABLE",
            "La carpeta de journals no se puede leer",
            {},
        ) from exc
    return str(path)


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        return _settings_payload(conn)


@router.put("/settings")
def put_settings(
    request: schemas.SettingsUpdate | None = None,
) -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        if request is not None:
            fields = request.model_fields_set
            updates: dict[str, Any] = {}
            if "journal_dir" in fields:
                value = request.journal_dir
                if cloud_mode():
                    if value is not None:
                        raise ApiError(
                            400,
                            "LOCAL_SETTING_ONLY",
                            "La carpeta de journals solo existe en el modo local",
                            {},
                        )
                else:
                    if value is not None:
                        value = _validate_journal_dir(value)
                    updates["journal_dir"] = value
            if (
                "include_colonia_default" in fields
                and request.include_colonia_default is not None
            ):
                updates["include_colonia_default"] = bool(
                    request.include_colonia_default
                )
            if updates:
                with conn:
                    for key, value in updates.items():
                        if cloud_mode():
                            conn.execute(
                                """
                                INSERT INTO settings(user_id, key, value_json)
                                VALUES (auth.uid(), ?, ?)
                                ON CONFLICT(user_id, key) DO UPDATE
                                SET value_json = excluded.value_json
                                """,
                                (key, json.dumps(value)),
                            )
                        else:
                            conn.execute(
                                """
                                INSERT INTO settings(key, value_json) VALUES (?, ?)
                                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json
                                """,
                                (key, json.dumps(value)),
                            )
        return _settings_payload(conn)
