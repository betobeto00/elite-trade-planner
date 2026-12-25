"""Rutas comerciales: planificador local de loops y gestión de jobs."""

from __future__ import annotations

import re
from typing import Annotated, Any

from fastapi import APIRouter, Body

from app.errors import ApiError
from app.schemas import LoopsRequest
from app.services import jobs
from app.services import routes as routes_service

router = APIRouter(prefix="/api/routes", tags=["routes"])

_JOB_ID_RE = re.compile(r"^[a-f0-9]{32}$")


def _check_job_id(job_id: str) -> None:
    if not _JOB_ID_RE.match(job_id):
        raise ApiError(404, "NOT_FOUND", "Job no encontrado")


@router.post("/loops", status_code=202)
def post_loops(payload: LoopsRequest) -> dict[str, Any]:
    """Crea un job local de búsqueda de loops (no bloquea; consultar /api/routes/jobs/{id})."""
    params = routes_service.prepare_loops_request(payload)
    job_id = jobs.submit_job(routes_service.JOB_KIND, params)
    return {"job_id": job_id, "status": "queued", "mode": "loops"}


def _reserved_mode() -> dict[str, Any]:
    raise ApiError(501, "NOT_IMPLEMENTED", "Modo disponible después del MVP (loops)")


@router.post("/route")
def post_route(_: Annotated[dict[str, Any] | None, Body()] = None) -> dict[str, Any]:
    """Contrato reservado para el modo route (post-MVP)."""
    return _reserved_mode()


@router.post("/enroute")
def post_enroute(_: Annotated[dict[str, Any] | None, Body()] = None) -> dict[str, Any]:
    """Contrato reservado para el modo enroute (post-MVP)."""
    return _reserved_mode()


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    """Estado, progreso y resultado del job (el cliente hace polling)."""
    _check_job_id(job_id)
    job = jobs.get_job(job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job no encontrado")
    return job


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    """Cancela un job pendiente o en ejecución; 409 si ya terminó."""
    _check_job_id(job_id)
    try:
        job = jobs.cancel_job(job_id)
    except ValueError as exc:
        raise ApiError(409, "CONFLICT", str(exc)) from exc
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job no encontrado")
    return job
