"""Estimación de materiales para subir rangos de ingenieros (E8.2)."""

from __future__ import annotations

import math
import sqlite3
from typing import Any

LOW_GRADE = 1
MODIFICATIONS_PER_RANK = 3
MODEL = "low_grade"

_RARITY_WEIGHTS = {
    "verycommon": 1,
    "common": 2,
    "standard": 3,
    "rare": 5,
    "veryrare": 8,
}

KIND_ORDER = {"raw": 0, "manufactured": 1, "encoded": 2}


def rolls_at_rank(grade: int, rank: int) -> int:
    """Tiradas para aplicar ``grade`` con el ingeniero en ``rank``."""
    grade = max(1, min(5, int(grade)))
    rank = max(1, min(5, int(rank)))
    return 5 - (max(grade, rank) - grade)


def _modifications_for_fraction(fraction: float) -> int:
    if fraction <= 0:
        return 0
    return max(1, math.ceil(fraction * MODIFICATIONS_PER_RANK - 0.01))


def modifications_for_progress(progress_needed: float) -> int:
    """Modificaciones G1 para cubrir un porcentaje de progreso de rango."""
    if progress_needed <= 0:
        return 0
    return _modifications_for_fraction(float(progress_needed) / 100.0)


def modifications_to_finish_rank(progress: float) -> int:
    """Modificaciones G1 para completar el rango desde ``progress``."""
    progress = max(0.0, min(100.0, float(progress)))
    return _modifications_for_fraction((100.0 - progress) / 100.0)


def _rarity_weight(rarity: str | None) -> int:
    return _RARITY_WEIGHTS.get(str(rarity or "").casefold(), 3)


def _cheapest_grade1_blueprint(
    conn: sqlite3.Connection, engineer_id: str
) -> dict[str, Any] | None:
    rows = conn.execute(
        """
        SELECT be.blueprint_id, b.module_type, b.name, b.max_grade,
               bi.material_key, bi.quantity, m.rarity
        FROM blueprint_engineers be
        JOIN blueprints b ON b.id = be.blueprint_id
        JOIN blueprint_grades bg
          ON bg.blueprint_id = b.id AND bg.grade = 1
        JOIN blueprint_ingredients bi
          ON bi.blueprint_id = b.id AND bi.grade = 1
        LEFT JOIN materials m ON m.key = bi.material_key
        WHERE be.engineer_id = ? AND be.max_grade >= 1
        ORDER BY be.blueprint_id, bi.material_key
        """,
        (engineer_id,),
    ).fetchall()
    if not rows:
        return None
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        blueprint_id = str(row["blueprint_id"])
        blueprint = grouped.setdefault(
            blueprint_id,
            {
                "id": blueprint_id,
                "module_type": str(row["module_type"]),
                "name": str(row["name"]),
                "max_grade": int(row["max_grade"]),
                "ingredients": [],
            },
        )
        blueprint["ingredients"].append(
            {
                "key": str(row["material_key"]),
                "quantity": int(row["quantity"]),
                "rarity": row["rarity"],
            }
        )
    candidates: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    for blueprint in grouped.values():
        ingredients = sorted(
            blueprint["ingredients"], key=lambda item: item["key"]
        )
        weighted_cost = sum(
            int(item["quantity"]) * _rarity_weight(item["rarity"])
            for item in ingredients
        )
        total_quantity = sum(int(item["quantity"]) for item in ingredients)
        blueprint["ingredients"] = ingredients
        blueprint["cost_units"] = weighted_cost
        candidates.append(
            (
                (
                    weighted_cost,
                    total_quantity,
                    len(ingredients),
                    str(blueprint["id"]),
                ),
                blueprint,
            )
        )
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def _rank_progress_value(value: Any) -> float:
    if value is None:
        return 0.0
    return float(value)


def _pending_upgrade(
    entry: dict[str, Any],
    *,
    direct: dict[str, Any] | None,
    referral_rows: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    unlocked = str(entry["status"]) == "unlocked"
    rank_current = entry["rank_current"]
    rank_progress = _rank_progress_value(entry["rank_progress"])
    direct_target = (
        int(direct["max_grade"])
        if direct is not None and int(direct["max_grade"]) > 1
        else None
    )
    direct_needs = direct_target is not None and (
        not unlocked
        or rank_current is None
        or int(rank_current) < direct_target
    )

    referral_rank: int | None = None
    referral_progress: float | None = None
    if referral_rows:
        referral_rank = max(
            int(row["rank_required"]) for row in referral_rows.values()
        )
        referral_progress = max(
            float(row["rank_progress_required"])
            for row in referral_rows.values()
            if int(row["rank_required"]) == referral_rank
        )
    ready = entry["referral_ready"]
    referral_needs = bool(referral_rows) and (
        ready is not True
        or (
            rank_current is not None
            and int(rank_current) < (referral_rank or 0)
        )
    )
    if not direct_needs and not referral_needs:
        return None

    target_rank = max(direct_target or 1, referral_rank or 1)
    progress_target = (
        referral_progress
        if referral_rows and target_rank == referral_rank
        else None
    )
    assumed = not (
        unlocked
        and rank_current is not None
        and int(rank_current) >= 1
    )
    start_rank = 1 if assumed else int(rank_current)
    start_progress = 0.0 if assumed else rank_progress

    steps: list[dict[str, Any]] = []
    rank = start_rank
    progress = start_progress
    while rank < target_rank:
        modifications = modifications_to_finish_rank(progress)
        rolls_per_modification = rolls_at_rank(LOW_GRADE, rank)
        steps.append(
            {
                "rank": rank,
                "progress_from": progress,
                "progress_to": 100.0,
                "modifications": modifications,
                "rolls_per_modification": rolls_per_modification,
                "rolls": modifications * rolls_per_modification,
            }
        )
        rank += 1
        progress = 0.0
    if progress_target is not None and progress < progress_target:
        modifications = modifications_for_progress(progress_target - progress)
        rolls_per_modification = rolls_at_rank(LOW_GRADE, rank)
        steps.append(
            {
                "rank": rank,
                "progress_from": progress,
                "progress_to": float(progress_target),
                "modifications": modifications,
                "rolls_per_modification": rolls_per_modification,
                "rolls": modifications * rolls_per_modification,
            }
        )

    if not steps:
        return None

    reasons: list[str] = []
    if direct_needs:
        reasons.append("direct")
    if referral_needs:
        reasons.append("referral")
    return {
        "rank_current": rank_current,
        "rank_progress": entry["rank_progress"],
        "rank_start": start_rank,
        "progress_start": start_progress,
        "rank_target": target_rank,
        "progress_target": progress_target,
        "assumed_start_rank": assumed,
        "reasons": reasons,
        "steps": steps,
    }


def _aggregate_materials(
    material_maps: list[dict[str, int]],
    material_engineers: dict[str, set[str]],
    inventory: dict[str, int],
    materials_catalog: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, int]]]:
    totals_map: dict[str, int] = {}
    for material_map in material_maps:
        for key, quantity in material_map.items():
            totals_map[key] = totals_map.get(key, 0) + int(quantity)
    totals: list[dict[str, Any]] = []
    for key, needed in totals_map.items():
        if needed <= 0:
            continue
        material = materials_catalog.get(
            key,
            {
                "key": key,
                "display_name": key,
                "display_name_en": key,
                "kind": "manufactured",
                "group": None,
                "rarity": None,
                "origin_notes": None,
            },
        )
        have = int(inventory.get(key, 0))
        missing = max(0, needed - have)
        totals.append(
            {
                "key": key,
                "display_name": material["display_name"],
                "display_name_en": material["display_name_en"],
                "kind": material["kind"],
                "group": material["group"],
                "rarity": material["rarity"],
                "origin_notes": material.get("origin_notes"),
                "needed": needed,
                "have": have,
                "missing": missing,
                "covered": have >= needed,
                "engineers": sorted(material_engineers.get(key, set())),
            }
        )
    totals.sort(
        key=lambda item: (
            KIND_ORDER.get(str(item.get("kind")), 99),
            str(item.get("group") or ""),
            str(item.get("key")),
        )
    )
    covered = [item for item in totals if item["covered"]]
    by_kind: dict[str, dict[str, int]] = {
        kind: {
            "types_needed": 0,
            "types_missing": 0,
            "quantity_needed": 0,
            "quantity_missing": 0,
        }
        for kind in ("raw", "manufactured", "encoded")
    }
    for item in totals:
        bucket = by_kind.setdefault(
            str(item["kind"]),
            {
                "types_needed": 0,
                "types_missing": 0,
                "quantity_needed": 0,
                "quantity_missing": 0,
            },
        )
        bucket["types_needed"] += 1
        if item["missing"] > 0:
            bucket["types_missing"] += 1
        bucket["quantity_needed"] += int(item["needed"])
        bucket["quantity_missing"] += int(item["missing"])
    return totals, covered, by_kind


def build_rank_upgrades(
    conn: sqlite3.Connection,
    *,
    unlock_plan: dict[str, Any],
    direct_assignments: dict[str, dict[str, Any]],
    inventory: dict[str, int],
    materials_catalog: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    referral_rows_all = conn.execute(
        """
        SELECT engineer_id, referrer_id, rank_required,
               rank_progress_required
        FROM engineer_referrals
        """
    ).fetchall()
    referrals = {
        str(row["engineer_id"]): {
            "referrer_id": str(row["referrer_id"]),
            "rank_required": int(row["rank_required"]),
            "rank_progress_required": float(row["rank_progress_required"]),
        }
        for row in referral_rows_all
    }
    entries_by_id = {
        str(entry["id"]): entry for entry in unlock_plan["engineers"]
    }
    referral_targets: dict[str, dict[str, dict[str, Any]]] = {}
    for target_id, referral in referrals.items():
        target = entries_by_id.get(target_id)
        if target is None or str(target["status"]) == "unlocked":
            continue
        referrer_id = referral["referrer_id"]
        referral_targets.setdefault(referrer_id, {})[target_id] = referral

    warnings: list[str] = []
    upgrade_entries: list[dict[str, Any]] = []
    material_maps: list[dict[str, int]] = []
    material_engineers: dict[str, set[str]] = {}
    total_modifications = 0
    total_rolls = 0
    assumed_count = 0

    for entry in unlock_plan["engineers"]:
        engineer_id = str(entry["id"])
        pending = _pending_upgrade(
            entry,
            direct=direct_assignments.get(engineer_id),
            referral_rows=referral_targets.get(engineer_id, {}),
        )
        if pending is None:
            continue
        modifications = sum(
            int(step["modifications"]) for step in pending["steps"]
        )
        rolls = sum(int(step["rolls"]) for step in pending["steps"])
        blueprint = _cheapest_grade1_blueprint(conn, engineer_id)
        materials: list[dict[str, int]] = []
        material_map: dict[str, int] = {}
        if blueprint is None:
            warnings.append(
                f"Sin blueprint G1 para estimar la subida de rango de "
                f"{entry['name']} ({engineer_id})"
            )
            blueprint_out = None
        else:
            material_map = {
                str(item["key"]): int(item["quantity"]) * rolls
                for item in blueprint["ingredients"]
                if rolls > 0
            }
            materials = [
                {"key": key, "quantity": quantity}
                for key, quantity in sorted(material_map.items())
            ]
            material_maps.append(material_map)
            for key in material_map:
                material_engineers.setdefault(key, set()).add(engineer_id)
            blueprint_out = {
                "id": blueprint["id"],
                "module_type": blueprint["module_type"],
                "name": blueprint["name"],
                "max_grade": blueprint["max_grade"],
                "cost_units": blueprint["cost_units"],
                "grade1_ingredients": [
                    {
                        "key": item["key"],
                        "quantity": item["quantity"],
                        "rarity": item["rarity"],
                    }
                    for item in blueprint["ingredients"]
                ],
            }
        if pending["assumed_start_rank"]:
            assumed_count += 1
        total_modifications += modifications
        total_rolls += rolls
        upgrade_entries.append(
            {
                "engineer_id": engineer_id,
                "name": entry["name"],
                "status": entry["status"],
                "rank_current": pending["rank_current"],
                "rank_progress": pending["rank_progress"],
                "rank_start": pending["rank_start"],
                "progress_start": pending["progress_start"],
                "rank_target": pending["rank_target"],
                "progress_target": pending["progress_target"],
                "assumed_start_rank": pending["assumed_start_rank"],
                "reasons": pending["reasons"],
                "blueprint": blueprint_out,
                "modifications": modifications,
                "rolls": rolls,
                "steps": pending["steps"],
                "materials": materials,
            }
        )

    totals, covered, by_kind = _aggregate_materials(
        material_maps, material_engineers, inventory, materials_catalog
    )
    return {
        "model": MODEL,
        "assumption": {
            "grade": LOW_GRADE,
            "modifications_per_rank": MODIFICATIONS_PER_RANK,
            "rolls_by_rank": {
                str(rank): rolls_at_rank(LOW_GRADE, rank)
                for rank in range(1, 6)
            },
            "note": (
                "Estimación: se completan 3 modificaciones G1 por salto de "
                "rango; las tiradas por modificación son orientativas porque "
                "la reputación exacta por tirada no está publicada."
            ),
        },
        "summary": {
            "engineers": len(upgrade_entries),
            "assumed_start_ranks": assumed_count,
            "modifications": total_modifications,
            "rolls": total_rolls,
            "types_needed": len(totals),
            "types_missing": sum(
                1 for item in totals if item["missing"] > 0
            ),
            "covered": len(covered),
        },
        "totals": totals,
        "by_kind": by_kind,
        "covered": covered,
        "engineers": upgrade_entries,
        "warnings": warnings,
    }


__all__ = [
    "LOW_GRADE",
    "MODEL",
    "MODIFICATIONS_PER_RANK",
    "build_rank_upgrades",
    "modifications_for_progress",
    "modifications_to_finish_rank",
    "rolls_at_rank",
]
