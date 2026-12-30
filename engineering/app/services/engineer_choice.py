"""Selección determinista del ingeniero principal y alternativas por módulo."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.services.unlock import EngineerStateIndex, is_unlocked

REGION_PRIORITY = {"bubble": 0, "colonia": 1, "other": 2}


def _engineer_rows(conn: sqlite3.Connection, ids: list[str]) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"""
        SELECT id, ed_id, display_name, region, domain, source_url, verified_at,
               needs_review
        FROM engineers WHERE id IN ({placeholders})
        """,
        ids,
    ).fetchall()
    return {
        str(row["id"]): {
            "id": row["id"],
            "ed_id": row["ed_id"],
            "name": row["display_name"],
            "region": row["region"],
            "domain": row["domain"],
            "source_url": row["source_url"],
            "verified_at": row["verified_at"],
            "needs_review": bool(row["needs_review"]),
        }
        for row in rows
    }


def eligible_engineers(
    conn: sqlite3.Connection,
    blueprint_id: str,
    target_grade: int,
    experimental_id: str | None,
    *,
    domain: str = "ship",
) -> list[dict[str, Any]]:
    """Ingenieros que ofrecen el blueprint al grado y, si existe, el experimental."""
    rows = conn.execute(
        """
        SELECT be.engineer_id, be.max_grade
        FROM blueprint_engineers be
        WHERE be.blueprint_id = ? AND be.max_grade >= ?
        ORDER BY be.engineer_id
        """,
        (blueprint_id, target_grade),
    ).fetchall()
    candidates = {str(row["engineer_id"]) for row in rows}
    if experimental_id:
        exp_rows = conn.execute(
            "SELECT engineer_id FROM experimental_engineers WHERE experimental_id = ?",
            (experimental_id,),
        ).fetchall()
        offered = {str(row["engineer_id"]) for row in exp_rows}
        candidates &= offered
    engineers = _engineer_rows(conn, sorted(candidates))
    return [
        engineers[engineer_id]
        for engineer_id in sorted(engineers)
        if engineers[engineer_id]["domain"] == domain
    ]


def _preference_key(
    engineer: dict[str, Any],
    *,
    target_grade: int,
    states: EngineerStateIndex,
) -> tuple[Any, ...]:
    state = states.get(engineer["id"], engineer["ed_id"])
    unlocked = int(is_unlocked(state))
    rank_ok = int(
        is_unlocked(state)
        and (target_grade <= 1 or (state.rank is not None and state.rank >= target_grade))
    )
    rank = state.rank if state.rank is not None else -1
    region = REGION_PRIORITY.get(str(engineer["region"]), 2)
    return (
        -unlocked,
        -rank_ok,
        -rank,
        region,
        str(engineer["name"]).lower(),
        str(engineer["id"]),
    )


def _alternative_payload(
    engineer: dict[str, Any], states: EngineerStateIndex
) -> dict[str, Any]:
    state = states.get(engineer["id"], engineer["ed_id"])
    return {
        "id": engineer["id"],
        "name": engineer["name"],
        "region": engineer["region"],
        "status": state.status,
        "rank_current": state.rank,
    }


def choose_engineer(
    conn: sqlite3.Connection,
    *,
    slot: str,
    item_symbol: str,
    module_type: str,
    blueprint_id: str,
    target_grade: int,
    experimental_id: str | None,
    declared_engineer_id: str | None,
    states: EngineerStateIndex,
    include_colonia: bool,
    domain: str = "ship",
) -> dict[str, Any]:
    """Elige ingeniero principal, alternativas y experimental válido del módulo."""
    warnings: list[str] = []
    unmatched: list[dict[str, Any]] = []

    experimental_row: dict[str, Any] | None = None
    experimental_valid = False
    if experimental_id:
        row = conn.execute(
            "SELECT id, module_type, name FROM experimentals WHERE id = ?",
            (experimental_id,),
        ).fetchone()
        if row is None:
            warnings.append(
                f"Experimental no encontrado en catálogo para {slot}: {experimental_id}"
            )
            unmatched.append(
                {"slot": slot, "item_symbol": item_symbol, "reason": "unknown_experimental"}
            )
        elif str(row["module_type"]) != module_type:
            warnings.append(
                f"Experimental {experimental_id} no corresponde a {module_type} en {slot}"
            )
            unmatched.append(
                {
                    "slot": slot,
                    "item_symbol": item_symbol,
                    "reason": "experimental_module_mismatch",
                }
            )
        else:
            experimental_row = {
                "id": row["id"],
                "name": row["name"],
            }
            experimental_valid = True

    base_candidates = eligible_engineers(
        conn,
        blueprint_id,
        target_grade,
        experimental_id if experimental_valid else None,
        domain=domain,
    )
    candidates = base_candidates
    if experimental_valid and not candidates:
        warnings.append(
            f"Ningún ingeniero elegible ofrece el experimental {experimental_row['name']} "
            f"en {slot}; se omite el experimental"
        )
        unmatched.append(
            {
                "slot": slot,
                "item_symbol": item_symbol,
                "reason": "experimental_unavailable",
            }
        )
        experimental_valid = False
        experimental_row = None
        candidates = eligible_engineers(
            conn, blueprint_id, target_grade, None, domain=domain
        )

    principal_pool = candidates
    if not include_colonia:
        principal_pool = [
            engineer for engineer in candidates if engineer["region"] != "colonia"
        ]

    principal: dict[str, Any] | None = None
    if not principal_pool:
        warnings.append(
            f"No hay ingenieros elegibles disponibles para {slot} "
            f"({module_type}, grado {target_grade})"
        )
    else:
        sorted_pool = sorted(
            principal_pool,
            key=lambda engineer: _preference_key(
                engineer, target_grade=target_grade, states=states
            ),
        )
        if declared_engineer_id:
            declared = next(
                (
                    engineer
                    for engineer in principal_pool
                    if engineer["id"] == declared_engineer_id
                ),
                None,
            )
            if declared is not None:
                principal = declared
            else:
                warnings.append(
                    f"El ingeniero declarado {declared_engineer_id} no es elegible para "
                    f"{slot}; se elige el mejor candidato"
                )
                principal = sorted_pool[0]
        else:
            principal = sorted_pool[0]

    alternatives = sorted(
        (
            engineer
            for engineer in candidates
            if principal is None or engineer["id"] != principal["id"]
        ),
        key=lambda engineer: _preference_key(
            engineer, target_grade=target_grade, states=states
        ),
    )

    if principal is None:
        experimental_valid = False
        experimental_row = None

    return {
        "engineer": principal,
        "alternatives": [_alternative_payload(item, states) for item in alternatives],
        "experimental": experimental_row if experimental_valid else None,
        "warnings": warnings,
        "unmatched": unmatched,
    }
