"""Endpoint del plan de ingeniería de una build."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query

from app.db import connection, ensure_db
from app.errors import ApiError
from app.services import planner

router = APIRouter(prefix="/api", tags=["plan"])


@router.get("/builds/{build_id}/plan")
def get_build_plan_endpoint(
    build_id: int,
    include_colonia: bool = Query(default=False),
    roll_model: Literal["rank5"] = Query(default="rank5"),
    use_loadout: bool = Query(default=False),
) -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        try:
            return planner.build_plan(
                conn,
                build_id,
                include_colonia=include_colonia,
                roll_model=roll_model,
                use_loadout=use_loadout,
            )
        except planner.PlanError as exc:
            raise ApiError(
                exc.status_code, exc.code, exc.message, exc.details
            ) from exc
