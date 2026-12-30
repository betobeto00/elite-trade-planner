"""Motor de plan de ingeniería: cruce build + snapshot del comandante."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.db import utc_now_iso
from app.services import (
    engineer_choice,
    loadout_discount,
    rank_upgrade,
    recipes,
    unlock,
)
from app.services.importer import CatalogLookup

ROLL_MODELS = {"rank5"}
KIND_ORDER = {"raw": 0, "manufactured": 1, "encoded": 2}

_UNRESOLVED_REASONS = {
    "unknown_module",
    "missing_blueprint",
    "unknown_blueprint",
    "invalid_grade",
    "grade_exceeds_blueprint",
}


class PlanError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def _latest_snapshot(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM commander_snapshots ORDER BY id DESC LIMIT 1"
    ).fetchone()


def _inventory(conn: sqlite3.Connection, snapshot_id: int) -> dict[str, int]:
    rows = conn.execute(
        "SELECT material_key, count FROM commander_materials WHERE snapshot_id = ?",
        (snapshot_id,),
    ).fetchall()
    inventory: dict[str, int] = {}
    for row in rows:
        key = str(row["material_key"])
        inventory[key] = inventory.get(key, 0) + int(row["count"])
    return inventory


def _material_rows(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT key, display_en, display_es, kind, group_name, rarity, origin_notes
        FROM materials
        """
    ).fetchall()
    return {
        str(row["key"]): {
            "key": row["key"],
            "display_name": row["display_es"] or row["display_en"],
            "display_name_en": row["display_en"],
            "kind": row["kind"],
            "group": row["group_name"],
            "rarity": row["rarity"],
            "origin_notes": row["origin_notes"],
        }
        for row in rows
    }


def _reason_warning(reason: str, slot: str, item_symbol: str, raw: str | None) -> str:
    if reason == "unknown_module":
        return f"Módulo desconocido en {slot}: {item_symbol}"
    if reason == "unknown_blueprint":
        return f"Blueprint no reconocido en {slot}: {raw or item_symbol}"
    if reason == "missing_blueprint":
        return f"Blueprint ausente en {slot}"
    if reason == "invalid_grade":
        return f"Grado inválido en {slot}: {raw or item_symbol}"
    if reason == "unknown_experimental":
        return f"Experimental no reconocido en {slot}: {raw or item_symbol}"
    return f"Módulo no resuelto en {slot} ({reason})"


def build_plan(
    conn: sqlite3.Connection,
    build_id: int,
    *,
    include_colonia: bool = False,
    roll_model: str = "rank5",
    use_loadout: bool = False,
) -> dict[str, Any]:
    if roll_model not in ROLL_MODELS:
        raise PlanError(
            "VALIDATION_ERROR",
            "Modelo de tiradas no soportado",
            422,
            {"roll_model": roll_model, "allowed": sorted(ROLL_MODELS)},
        )

    build = conn.execute(
        "SELECT id, name, ship_type, ship_ident, ship_name FROM builds WHERE id = ?",
        (build_id,),
    ).fetchone()
    if build is None:
        raise PlanError(
            "BUILD_NOT_FOUND",
            "Build no encontrada",
            404,
            {"id": build_id},
        )

    snapshot = _latest_snapshot(conn)
    if snapshot is None:
        raise PlanError(
            "NO_COMMANDER_STATE",
            "Primero actualiza el estado del comandante",
            409,
            {},
        )
    snapshot_id = int(snapshot["id"])
    inventory = _inventory(conn, snapshot_id)
    states = unlock.load_commander_engineers(conn, snapshot_id)
    loadout = loadout_discount.load_loadout_context(
        conn, snapshot, build, use_loadout=use_loadout
    )
    lookup = CatalogLookup(conn) if loadout.status == "matched" else None

    module_rows = conn.execute(
        """
        SELECT *
        FROM build_modules
        WHERE build_id = ? AND engineered = 1
        ORDER BY id
        """,
        (build_id,),
    ).fetchall()

    warnings: list[str] = []
    if loadout.status == "missing":
        warnings.append(
            "El snapshot no incluye Loadout; no se descuentan grados ya aplicados"
        )
    elif loadout.status == "ship_mismatch":
        warnings.append(
            "El Loadout activo no coincide con la nave de la build; "
            "no se descuentan grados ya aplicados"
        )
    unmatched: list[dict[str, Any]] = []
    modules_out: list[dict[str, Any]] = []
    material_maps: list[dict[str, int]] = []
    direct_assignments: dict[str, dict[str, Any]] = {}
    direct_order: list[str] = []

    for row in module_rows:
        slot = str(row["slot"] or "Module")
        item_symbol = str(row["item_symbol"] or "")
        reasons = [
            reason
            for reason in str(row["unmatched_reason"] or "").split(",")
            if reason
        ]

        blueprint_row: sqlite3.Row | None = None
        blueprint_id = row["blueprint_id"]
        if blueprint_id is not None:
            blueprint_row = conn.execute(
                "SELECT id, module_type, name, domain, max_grade FROM blueprints WHERE id = ?",
                (blueprint_id,),
            ).fetchone()

        target_grade = (
            int(row["target_grade"]) if row["target_grade"] is not None else None
        )
        module_type = row["module_type"]
        unresolved = False
        if (
            module_type is None
            or blueprint_row is None
            or target_grade is None
            or str(blueprint_row["module_type"]) != str(module_type)
        ):
            unresolved = True
        elif target_grade > int(blueprint_row["max_grade"]):
            if "grade_exceeds_blueprint" not in reasons:
                reasons.append("grade_exceeds_blueprint")
            unresolved = True

        if unresolved:
            if not reasons:
                reasons = ["unknown_module"]
            for reason in reasons:
                unmatched.append(
                    {"slot": slot, "item_symbol": item_symbol, "reason": reason}
                )
                warnings.append(
                    _reason_warning(
                        reason, slot, item_symbol, row["experimental_raw"]
                    )
                )
            continue

        assert blueprint_row is not None
        blueprint_id = str(blueprint_row["id"])
        target_grade = int(target_grade)
        module_warnings: list[str] = []

        for reason in reasons:
            if reason == "grade_exceeds_blueprint":
                continue
            unmatched.append(
                {"slot": slot, "item_symbol": item_symbol, "reason": reason}
            )
            message = _reason_warning(
                reason, slot, item_symbol, row["experimental_raw"]
            )
            module_warnings.append(message)

        discount = loadout_discount.NO_DISCOUNT
        if lookup is not None:
            discount = loadout_discount.module_discount(
                loadout.modules.get(slot.casefold()),
                item_symbol=item_symbol,
                module_type=str(module_type),
                blueprint_id=blueprint_id,
                target_grade=target_grade,
                experimental_id=row["experimental_id"],
                target_has_experimental=bool(
                    row["experimental_id"] or row["experimental_raw"]
                ),
                lookup=lookup,
            )

        module_engineer: dict[str, Any] | None = None
        alternatives: list[dict[str, Any]] = []
        experimental: dict[str, Any] | None = None
        if discount.satisfied:
            if row["experimental_id"] is not None:
                experimental_row = conn.execute(
                    "SELECT id, name FROM experimentals WHERE id = ?",
                    (row["experimental_id"],),
                ).fetchone()
                if experimental_row is not None:
                    experimental = {
                        "id": experimental_row["id"],
                        "name": experimental_row["name"],
                    }
            rolls, materials, material_map = recipes.module_materials(
                conn,
                blueprint_id,
                target_grade,
                row["experimental_id"],
                current_grade=discount.current_grade,
                apply_experimental=False,
            )
            material_maps.append(material_map)
        else:
            selection = engineer_choice.choose_engineer(
                conn,
                slot=slot,
                item_symbol=item_symbol,
                module_type=str(module_type),
                blueprint_id=blueprint_id,
                target_grade=target_grade,
                experimental_id=row["experimental_id"],
                declared_engineer_id=row["declared_engineer_id"],
                states=states,
                include_colonia=include_colonia,
                domain=str(blueprint_row["domain"]),
            )
            module_warnings.extend(selection["warnings"])
            unmatched.extend(selection["unmatched"])

            principal = selection["engineer"]
            experimental = selection["experimental"]
            alternatives = selection["alternatives"]
            experimental_id = experimental["id"] if experimental else None
            rolls, materials, material_map = recipes.module_materials(
                conn,
                blueprint_id,
                target_grade,
                experimental_id,
                current_grade=discount.current_grade,
                apply_experimental=not discount.experimental_already_applied,
            )
            material_maps.append(material_map)

            if principal is not None:
                state = states.get(principal["id"], principal["ed_id"])
                module_engineer = {
                    "id": principal["id"],
                    "name": principal["name"],
                    "region": principal["region"],
                    "status": state.status,
                    "rank_current": state.rank,
                    "rank_required": target_grade,
                    "rank_ok": unlock.rank_ok_for(state, target_grade),
                    "status_ok": state.status == "unlocked",
                }
                if principal["id"] not in direct_order:
                    direct_order.append(str(principal["id"]))
                assignment = direct_assignments.setdefault(
                    str(principal["id"]), {"max_grade": 0, "blueprints": set()}
                )
                assignment["max_grade"] = max(
                    int(assignment["max_grade"]), target_grade
                )
                assignment["blueprints"].add(blueprint_id)

        warnings.extend(module_warnings)
        modules_out.append(
            {
                "index": len(modules_out),
                "slot": slot,
                "item_symbol": item_symbol,
                "module_type": module_type,
                "display_name": row["display_name"],
                "blueprint": {
                    "id": blueprint_id,
                    "name": blueprint_row["name"],
                    "max_grade": int(blueprint_row["max_grade"]),
                },
                "target_grade": target_grade,
                "current_grade": discount.current_grade,
                "experimental": experimental,
                "experimental_already_applied": (
                    discount.experimental_already_applied
                ),
                "satisfied": discount.satisfied,
                "engineer": module_engineer,
                "alternatives": alternatives,
                "rolls": rolls,
                "materials": materials,
                "warnings": module_warnings,
            }
        )

    unlock_plan = unlock.build_unlock_plan(
        conn,
        snapshot_id=snapshot_id,
        states=states,
        inventory=inventory,
        direct_assignments=direct_assignments,
        direct_order=direct_order,
    )
    warnings.extend(unlock_plan["warnings"])

    materials_catalog = _material_rows(conn)
    rank_upgrades = rank_upgrade.build_rank_upgrades(
        conn,
        unlock_plan=unlock_plan,
        direct_assignments=direct_assignments,
        inventory=inventory,
        materials_catalog=materials_catalog,
    )
    warnings.extend(rank_upgrades["warnings"])
    totals_map = recipes.aggregate_material_maps(material_maps)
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

    blueprint_groups = {
        (str(module["module_type"]), str(module["blueprint"]["id"]))
        for module in modules_out
    }
    unlock_summary = unlock_plan["summary"]
    summary = {
        "engineered_modules": len(modules_out),
        "blueprint_groups": len(blueprint_groups),
        "engineers_required": unlock_summary["engineers_required"],
        "engineers_total": unlock_summary["engineers_total"],
        "engineers_in_unlock_order": unlock_summary["engineers_in_unlock_order"],
        "engineers_locked": unlock_summary["engineers_locked"],
        "engineers_rank_insufficient": unlock_summary[
            "engineers_rank_insufficient"
        ],
        "materials": {
            "types_needed": len(totals),
            "types_missing": sum(1 for item in totals if item["missing"] > 0),
            "covered": len(covered),
        },
        "unlock_materials_missing": unlock_summary["unlock_materials_missing"],
    }

    return {
        "build_id": int(build["id"]),
        "build_name": build["name"],
        "generated_at": utc_now_iso(),
        "assumptions": {
            "roll_model": roll_model,
            "rolls_by_grade": {
                str(grade): recipes.rolls_for_grade(grade)
                for grade in sorted(recipes.ROLLS_BY_GRADE)
            },
            "include_colonia": bool(include_colonia),
            "from_grade": 1,
            "use_loadout": bool(use_loadout),
            "loadout_status": loadout.status,
            "loadout_at": snapshot["loadout_at"],
            "snapshot_id": snapshot_id,
            "materials_at": snapshot["materials_at"],
            "engineers_at": snapshot["engineers_at"],
        },
        "summary": summary,
        "modules": modules_out,
        "engineers": unlock_plan["engineers"],
        "unlock_order": unlock_plan["unlock_order"],
        "materials": {
            "totals": totals,
            "by_kind": by_kind,
            "covered": covered,
        },
        "unlock_materials": unlock_plan["unlock_materials"],
        "rank_upgrades": rank_upgrades,
        "warnings": warnings,
        "unmatched": unmatched,
    }
