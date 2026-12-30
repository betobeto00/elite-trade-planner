"""Endpoints del catálogo de ingeniería y estado de comandante asociado."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from typing import Any

from fastapi import APIRouter, Request, Response

from app import schemas
from app.catalog_loader import (
    CatalogLoadError,
    CatalogRefreshConflict,
    catalog_status,
    run_catalog_load,
)
from app.config import cloud_mode
from app.db import connection, ensure_db
from app.errors import ApiError

logger = logging.getLogger("etp.engineering.api.catalog")

router = APIRouter(prefix="/api", tags=["catalog"])

SOURCE_ORDER = {
    "edengineer": 0,
    "curated_engineers": 1,
    "curated_modules": 2,
    "curated_material_aliases": 3,
    "curated_blueprint_aliases": 4,
    "curated_experimental_aliases": 5,
}


def _etag_payload(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return '"' + hashlib.sha256(encoded).hexdigest()[:32] + '"'


def _cached_catalog_response(
    request: Request, response: Response, payload: dict[str, Any]
) -> dict[str, Any] | Response:
    etag = _etag_payload(payload)
    headers = {"ETag": etag, "Cache-Control": "private, max-age=60"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return payload


def _ordered_status(conn: sqlite3.Connection) -> dict[str, Any]:
    status = catalog_status(conn)
    status["sources"] = sorted(
        status["sources"],
        key=lambda row: (
            SOURCE_ORDER.get(row["source"], 99),
            row["source"],
        ),
    )
    return status


def _latest_snapshot_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        "SELECT id FROM commander_snapshots ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return int(row["id"]) if row is not None else None


def _commander_state_maps(
    conn: sqlite3.Connection, snapshot_id: int | None
) -> tuple[dict[str, sqlite3.Row], dict[int, sqlite3.Row]]:
    if snapshot_id is None:
        return {}, {}
    by_engineer_id: dict[str, sqlite3.Row] = {}
    by_ed_id: dict[int, sqlite3.Row] = {}
    rows = conn.execute(
        """
        SELECT engineer_id, engineer_name, ed_id, status, rank, rank_progress
        FROM commander_engineers WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchall()
    for row in rows:
        if row["engineer_id"]:
            by_engineer_id[str(row["engineer_id"])] = row
        by_ed_id[int(row["ed_id"])] = row
    return by_engineer_id, by_ed_id


def _state_for_engineer(
    by_engineer_id: dict[str, sqlite3.Row],
    by_ed_id: dict[int, sqlite3.Row],
    engineer_id: str,
    ed_id: int | None,
) -> sqlite3.Row | None:
    row = by_engineer_id.get(engineer_id)
    if row is not None:
        return row
    if ed_id is not None:
        return by_ed_id.get(int(ed_id))
    return None


def _referral_ready(
    status: str, rank: int | None, rank_progress: float | None
) -> bool | None:
    if status == "unknown":
        return None
    if status != "unlocked":
        return False
    if rank is None:
        return None
    if rank > 3:
        return True
    if rank == 3:
        if rank_progress is None:
            return None
        return rank_progress >= 33.34
    return False


def _status_payload(row: sqlite3.Row | None) -> dict[str, Any]:
    status = str(row["status"]) if row is not None else "unknown"
    rank = int(row["rank"]) if row is not None and row["rank"] is not None else None
    progress = (
        float(row["rank_progress"])
        if row is not None and row["rank_progress"] is not None
        else None
    )
    return {
        "status": status,
        "rank": rank,
        "rank_progress": progress,
        "referral_ready": _referral_ready(status, rank, progress),
    }


@router.get("/catalog/status")
def get_catalog_status() -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        return _ordered_status(conn)


@router.post("/catalog/refresh")
def refresh_catalog(
    payload: schemas.CatalogRefreshRequest | None = None,
) -> dict[str, Any]:
    _ = payload
    if cloud_mode():
        raise ApiError(
            400,
            "LOCAL_ONLY",
            "En la nube el catálogo se carga desde el seed al arrancar",
            {},
        )
    ensure_db()
    with connection() as conn:
        try:
            run_catalog_load(conn)
        except CatalogRefreshConflict as exc:
            raise ApiError(
                409,
                "CATALOG_REFRESH_CONFLICT",
                "La recarga del catálogo entraría en conflicto con builds guardadas",
                {"missing_ids": exc.missing_ids},
            ) from exc
        except CatalogLoadError as exc:
            logger.exception("Seed de catálogo inválido")
            raise ApiError(
                500,
                "CATALOG_REFRESH_FAILED",
                "No se pudo validar el seed del catálogo",
                {"reason": str(exc)},
            ) from exc
        return {**_ordered_status(conn), "reloaded": True}


@router.get("/materials", response_model=None)
def list_materials(
    request: Request, response: Response
) -> dict[str, Any] | Response:
    ensure_db()
    with connection() as conn:
        rows = conn.execute(
            """
            SELECT key, display_en, display_es, kind, group_name, rarity, origin_notes
            FROM materials ORDER BY kind, key
            """
        ).fetchall()
    materials = [
        {
            "key": row["key"],
            "display_name": row["display_es"] or row["display_en"],
            "display_name_en": row["display_en"],
            "kind": row["kind"],
            "group": row["group_name"],
            "rarity": row["rarity"],
            "origin_notes": row["origin_notes"],
        }
        for row in rows
    ]
    return _cached_catalog_response(request, response, {"materials": materials})


@router.get("/engineers", response_model=None)
def list_engineers(
    request: Request, response: Response
) -> dict[str, Any] | Response:
    ensure_db()
    with connection() as conn:
        snapshot_id = _latest_snapshot_id(conn)
        by_engineer_id, by_ed_id = _commander_state_maps(conn, snapshot_id)
        rows = conn.execute(
            """
            SELECT e.id, e.ed_id, e.display_name, e.system, e.station, e.region,
                   e.domain, e.discovered, e.needs_review, e.source_url,
                   e.verified_at,
                   (SELECT MAX(be.max_grade) FROM blueprint_engineers be
                    WHERE be.engineer_id = e.id) AS max_grade_offered
            FROM engineers e
            ORDER BY e.display_name
            """
        ).fetchall()
    engineers = []
    for row in rows:
        state = _state_for_engineer(
            by_engineer_id, by_ed_id, row["id"], row["ed_id"]
        )
        engineers.append(
            {
                "id": row["id"],
                "name": row["display_name"],
                "system": row["system"],
                "station": row["station"],
                "region": row["region"],
                "domain": row["domain"],
                "discovered": row["discovered"],
                "needs_review": bool(row["needs_review"]),
                "max_grade_offered": row["max_grade_offered"],
                **_status_payload(state),
            }
        )
    return _cached_catalog_response(request, response, {"engineers": engineers})


@router.get("/engineers/{engineer_id}")
def get_engineer(engineer_id: str) -> dict[str, Any]:
    ensure_db()
    with connection() as conn:
        engineer = conn.execute(
            """
            SELECT id, ed_id, edengineer_name, journal_name, display_name,
                   system, station, region, domain, discovered, notes,
                   needs_review, source_url, verified_at
            FROM engineers WHERE id = ?
            """,
            (engineer_id,),
        ).fetchone()
        if engineer is None:
            raise ApiError(
                404,
                "ENGINEER_NOT_FOUND",
                "Ingeniero no encontrado",
                {"id": engineer_id},
            )

        snapshot_id = _latest_snapshot_id(conn)
        by_engineer_id, by_ed_id = _commander_state_maps(conn, snapshot_id)
        state = _state_for_engineer(
            by_engineer_id, by_ed_id, engineer["id"], engineer["ed_id"]
        )

        referral = conn.execute(
            """
            SELECT referrer_id, rank_required, rank_progress_required
            FROM engineer_referrals WHERE engineer_id = ?
            """,
            (engineer_id,),
        ).fetchone()

        requirements_rows = conn.execute(
            """
            SELECT kind, target, value, quantity, unit, item_key, item_name,
                   auto_detectable, mandatory, notes, sort_order
            FROM engineer_requirements
            WHERE engineer_id = ?
            ORDER BY sort_order, id
            """,
            (engineer_id,),
        ).fetchall()

        inventory: dict[str, int] = {}
        if snapshot_id is not None:
            for row in conn.execute(
                "SELECT material_key, count FROM commander_materials WHERE snapshot_id = ?",
                (snapshot_id,),
            ).fetchall():
                key = str(row["material_key"])
                inventory[key] = inventory.get(key, 0) + int(row["count"])

        blueprint_rows = conn.execute(
            """
            SELECT b.id AS blueprint_id, b.module_type, b.name, be.max_grade
            FROM blueprint_engineers be
            JOIN blueprints b ON b.id = be.blueprint_id
            WHERE be.engineer_id = ?
            ORDER BY b.module_type, b.name
            """,
            (engineer_id,),
        ).fetchall()

    requirements = []
    for row in requirements_rows:
        item: dict[str, Any] = {
            "kind": row["kind"],
            "target": row["target"],
            "value": row["value"],
            "quantity": row["quantity"],
            "unit": row["unit"],
            "item_key": row["item_key"],
            "item_name": row["item_name"],
            "auto_detectable": bool(row["auto_detectable"]),
            "mandatory": bool(row["mandatory"]),
            "notes": row["notes"],
            "sort_order": row["sort_order"],
        }
        if row["auto_detectable"] and row["item_key"] and row["quantity"] is not None:
            if snapshot_id is None:
                item["have"] = None
                item["missing"] = None
            else:
                have = inventory.get(str(row["item_key"]), 0)
                quantity = int(row["quantity"])
                item["have"] = have
                item["missing"] = max(0, quantity - have)
        requirements.append(item)

    blueprints = [
        {
            "blueprint_id": row["blueprint_id"],
            "module_type": row["module_type"],
            "name": row["name"],
            "max_grade": row["max_grade"],
        }
        for row in blueprint_rows
    ]

    return {
        "engineer": {
            "id": engineer["id"],
            "name": engineer["display_name"],
            "system": engineer["system"],
            "station": engineer["station"],
            "region": engineer["region"],
            "domain": engineer["domain"],
            "discovered": engineer["discovered"],
            "notes": engineer["notes"],
            "needs_review": bool(engineer["needs_review"]),
            "source_url": engineer["source_url"],
            "verified_at": engineer["verified_at"],
        },
        "status": _status_payload(state),
        "referral": (
            {
                "referrer_id": referral["referrer_id"],
                "rank_required": referral["rank_required"],
                "rank_progress_required": referral["rank_progress_required"],
            }
            if referral is not None
            else None
        ),
        "requirements": requirements,
        "blueprints": blueprints,
    }
