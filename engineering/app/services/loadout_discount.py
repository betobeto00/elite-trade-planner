"""Descuento de ingeniería según el Loadout de la nave activa (E8.1)."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from app.services.importer import CatalogLookup
from app.sources.edsy import normalize_ship_type


@dataclass(frozen=True)
class LoadoutContext:
    status: str
    modules: dict[str, sqlite3.Row]


@dataclass(frozen=True)
class ModuleDiscount:
    current_grade: int = 0
    experimental_already_applied: bool = False
    satisfied: bool = False


NO_DISCOUNT = ModuleDiscount()


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _ship_matches(snapshot: sqlite3.Row, build: sqlite3.Row) -> bool:
    active_type = normalize_ship_type(snapshot["active_ship_type"])
    target_type = normalize_ship_type(build["ship_type"])
    active_ident = _clean(snapshot["active_ship_ident"])
    target_ident = _clean(build["ship_ident"])

    type_match = bool(
        active_type and target_type and active_type == target_type
    )
    ident_match = bool(
        active_ident
        and target_ident
        and active_ident.casefold() == target_ident.casefold()
    )
    if active_type and target_type and not type_match:
        return False
    if active_ident and target_ident and not ident_match:
        return False
    return type_match or ident_match


def load_loadout_context(
    conn: sqlite3.Connection,
    snapshot: sqlite3.Row,
    build: sqlite3.Row,
    *,
    use_loadout: bool,
) -> LoadoutContext:
    if not use_loadout:
        return LoadoutContext(status="disabled", modules={})

    rows = conn.execute(
        """
        SELECT slot, item_symbol, module_type, engineering_json
        FROM commander_loadout_modules
        WHERE snapshot_id = ?
        """,
        (int(snapshot["id"]),),
    ).fetchall()
    if not rows:
        return LoadoutContext(status="missing", modules={})
    if not _ship_matches(snapshot, build):
        return LoadoutContext(status="ship_mismatch", modules={})

    modules: dict[str, sqlite3.Row] = {}
    for row in rows:
        slot = _clean(row["slot"]).casefold()
        if slot:
            modules[slot] = row
    return LoadoutContext(status="matched", modules=modules)


def _normalized_keys(obj: dict[str, Any]) -> dict[str, Any]:
    return {
        re.sub(r"[^a-z0-9]", "", str(key).lower()): value
        for key, value in obj.items()
    }


def _first_string(mapped: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = mapped.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _grade_from(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    grade: int | None = None
    if isinstance(value, int):
        grade = value
    elif isinstance(value, float):
        if value.is_integer():
            grade = int(value)
    elif isinstance(value, str):
        match = re.fullmatch(r"[Gg]?\s*(\d+)(?:\.0+)?", value.strip())
        if match:
            grade = int(match.group(1))
    if grade is None or not 1 <= grade <= 5:
        return None
    return grade


def _engineering_fields(raw_json: str | None) -> dict[str, Any] | None:
    if not raw_json:
        return None
    try:
        raw = json.loads(raw_json)
    except (TypeError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    return _normalized_keys(raw)


def module_discount(
    active: sqlite3.Row | None,
    *,
    item_symbol: str,
    module_type: str,
    blueprint_id: str,
    target_grade: int,
    experimental_id: str | None,
    target_has_experimental: bool,
    lookup: CatalogLookup,
) -> ModuleDiscount:
    if active is None:
        return NO_DISCOUNT
    if _clean(active["item_symbol"]).casefold() != _clean(item_symbol).casefold():
        return NO_DISCOUNT

    fields = _engineering_fields(active["engineering_json"])
    if fields is None:
        return NO_DISCOUNT

    raw_blueprint = _first_string(
        fields,
        "blueprintname",
        "blueprint",
        "blueprintsymbol",
        "blueprintid",
    )
    if raw_blueprint is None:
        return NO_DISCOUNT
    if lookup.resolve_blueprint(module_type, raw_blueprint) != blueprint_id:
        return NO_DISCOUNT

    grade_value = next(
        (fields[key] for key in ("level", "grade", "targetgrade") if key in fields),
        None,
    )
    grade = _grade_from(grade_value)
    if grade is None:
        return NO_DISCOUNT

    raw_experimental = _first_string(
        fields,
        "experimentaleffect",
        "experimental",
        "experimentalsymbol",
        "effect",
    )
    active_experimental = (
        lookup.resolve_experimental(module_type, raw_experimental)
        if raw_experimental
        else None
    )
    experimental_match = bool(
        experimental_id and active_experimental == experimental_id
    )
    experimental_satisfied = (
        not target_has_experimental or experimental_match
    )
    return ModuleDiscount(
        current_grade=grade,
        experimental_already_applied=experimental_match,
        satisfied=grade >= target_grade and experimental_satisfied,
    )


__all__ = [
    "LoadoutContext",
    "ModuleDiscount",
    "NO_DISCOUNT",
    "load_loadout_context",
    "module_discount",
]
