"""Cálculo de tiradas y materiales de ingeniería (modelo de rango 5)."""

from __future__ import annotations

import sqlite3
from typing import Any

ROLL_MODEL = "rank5"
ROLLS_BY_GRADE: dict[int, int] = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5}


def rolls_for_grade(grade: int) -> int:
    return ROLLS_BY_GRADE.get(grade, grade)


def blueprint_recipe(
    conn: sqlite3.Connection,
    blueprint_id: str,
    target_grade: int,
    *,
    current_grade: int = 0,
) -> list[dict[str, Any]]:
    """Receta por grado con las tiradas totales para ``target_grade``.

    ``current_grade`` es el grado ya aplicado en la nave activa; sus tiradas
    y materiales no se vuelven a pedir.
    """
    rows = conn.execute(
        """
        SELECT grade, material_key, quantity
        FROM blueprint_ingredients
        WHERE blueprint_id = ?
        ORDER BY grade, material_key
        """,
        (blueprint_id,),
    ).fetchall()
    by_grade: dict[int, list[tuple[str, int]]] = {}
    for row in rows:
        by_grade.setdefault(int(row["grade"]), []).append(
            (str(row["material_key"]), int(row["quantity"]))
        )
    rolls: list[dict[str, Any]] = []
    start_grade = max(0, int(current_grade)) + 1
    for grade in range(start_grade, target_grade + 1):
        roll_count = rolls_for_grade(grade)
        ingredients = [
            {"key": key, "quantity": quantity * roll_count}
            for key, quantity in sorted(by_grade.get(grade, []))
        ]
        rolls.append(
            {
                "grade": grade,
                "rolls": roll_count,
                "ingredients": ingredients,
            }
        )
    return rolls


def experimental_recipe(
    conn: sqlite3.Connection, experimental_id: str | None
) -> dict[str, int]:
    """Ingredientes de un experimental (se consumen una vez por módulo)."""
    if not experimental_id:
        return {}
    rows = conn.execute(
        """
        SELECT material_key, quantity
        FROM experimental_ingredients
        WHERE experimental_id = ?
        ORDER BY material_key
        """,
        (experimental_id,),
    ).fetchall()
    return {str(row["material_key"]): int(row["quantity"]) for row in rows}


def aggregate_material_maps(maps: list[dict[str, int]]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for material_map in maps:
        for key, quantity in material_map.items():
            totals[key] = totals.get(key, 0) + int(quantity)
    return totals


def module_materials(
    conn: sqlite3.Connection,
    blueprint_id: str,
    target_grade: int,
    experimental_id: str | None,
    *,
    current_grade: int = 0,
    apply_experimental: bool = True,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Devuelve ``(rolls, materials, material_map)`` de un módulo."""
    rolls = blueprint_recipe(
        conn, blueprint_id, target_grade, current_grade=current_grade
    )
    material_map: dict[str, int] = {}
    for roll in rolls:
        for ingredient in roll["ingredients"]:
            key = ingredient["key"]
            material_map[key] = material_map.get(key, 0) + ingredient["quantity"]
    if apply_experimental:
        for key, quantity in experimental_recipe(conn, experimental_id).items():
            material_map[key] = material_map.get(key, 0) + quantity
    materials = [
        {"key": key, "quantity": quantity}
        for key, quantity in sorted(material_map.items())
    ]
    return rolls, materials, material_map
