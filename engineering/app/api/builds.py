"""Endpoints de importación y gestión de builds."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response

from app import schemas
from app.db import connection, ensure_db
from app.errors import ApiError
from app.services import importer
from app.sources.edsy import BuildImportError

router = APIRouter(prefix="/api", tags=["builds"])


def _not_found(build_id: int) -> ApiError:
    return ApiError(
        404,
        "BUILD_NOT_FOUND",
        "Build no encontrada",
        {"id": build_id},
    )


@router.post("/builds/import", status_code=201)
def import_build_endpoint(request: schemas.ImportBuildRequest) -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        try:
            build = importer.import_build(
                conn,
                name=request.name,
                source_format=request.source_format,
                payload=request.payload,
            )
        except BuildImportError as exc:
            raise ApiError(exc.status_code, exc.code, exc.message, exc.details) from exc
    return {"build": build}


@router.get("/builds")
def list_builds_endpoint() -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        return {"builds": importer.list_builds(conn)}


@router.get("/builds/{build_id}")
def get_build_endpoint(build_id: int) -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        build = importer.get_build(conn, build_id)
    if build is None:
        raise _not_found(build_id)
    return {"build": build}


@router.patch("/builds/{build_id}")
def rename_build_endpoint(
    build_id: int, request: schemas.BuildRenameRequest
) -> dict[str, Any]:
    ensure_db()
    clean_name = request.name.strip()
    if not clean_name:
        raise ApiError(
            422,
            "VALIDATION_ERROR",
            "Solicitud inválida",
            {
                "errors": [
                    {
                        "loc": ["body", "name"],
                        "msg": "El nombre no puede estar vacío",
                        "type": "value_error",
                    }
                ]
            },
        )
    with connection() as conn:
        build = importer.rename_build(conn, build_id, clean_name)
    if build is None:
        raise _not_found(build_id)
    return {"build": build}


@router.delete("/builds/{build_id}", status_code=204)
def delete_build_endpoint(build_id: int) -> Response:
    ensure_db()
    with connection() as conn:
        deleted = importer.delete_build(conn, build_id)
    if not deleted:
        raise _not_found(build_id)
    return Response(status_code=204)
