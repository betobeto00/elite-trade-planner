"""Normalización de builds importadas (EDSY, SLEF, journal o JSON auxiliar)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from typing import Any

from app.catalog_loader import alias_slug
from app.db import utc_now_iso
from app.sources.edsy import (
    BuildImportError,
    ParsedBuild,
    ParsedModule,
    _parse_module_entry,
    decode_edsy_url,
    normalize_edsy_export_build,
    normalize_ship_type,
    parse_journal_loadout,
    parse_slef,
)

ALLOWED_FORMATS = {"edsy_url", "slef", "journal_loadout", "normalized"}
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024

_RATING_TO_CLASS = {"A": 5, "B": 4, "C": 3, "D": 2, "E": 1, "F": 1, "G": 1, "H": 1, "I": 1}
_CLASS_TO_RATING = {5: "A", 4: "B", 3: "C", 2: "D", 1: "E"}
_EDSY_BLUEPRINT_ALIASES = {
    ("Thrusters", "dirty-tuning"): "thrusters-dirty-drive-tuning",
    ("Thrusters", "engine-dirty"): "thrusters-dirty-drive-tuning",
    (
        "Frame Shift Drive",
        "increased-range",
    ): "frame-shift-drive-increased-fsd-range",
}

_TEXT_LINE_RE = re.compile(
    r"^\s*(?P<size>[0-4])\s*(?P<rating>[A-Za-z])\s*"
    r"(?:/\s*(?P<mount>[FfGgTt]))?\s+"
    r"(?P<name>[^()]+?)\s*"
    r"(?:\((?P<eng>.+)\))?\s*$"
)
_COUNT_PREFIX_RE = re.compile(r"^\s*(?P<count>\d+)\s*[x×]\s*")
_DISPLAY_DESC_RE = re.compile(r"\b([0-4])([A-I])(?:/([FGT]))?\b", re.IGNORECASE)
_ENG_GRADE_RE = re.compile(r"^(?P<bp>.+?)\s+(?:G|g)\s*(?P<grade>[1-5])$")


def _json_bytes(value: Any) -> int:
    try:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        text = json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
    return len(text.encode("utf-8"))


def _ensure_payload_size(payload: Any) -> None:
    if _json_bytes(payload) > MAX_PAYLOAD_BYTES:
        raise BuildImportError(
            "PAYLOAD_TOO_LARGE",
            "El payload supera el máximo de 2 MB",
            {"max_bytes": MAX_PAYLOAD_BYTES},
            422,
        )


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _mount_letter_from_symbol(symbol: str) -> str | None:
    tokens = set(symbol.lower().split("_"))
    if "fixed" in tokens:
        return "F"
    if "gimbal" in tokens:
        return "G"
    if "turret" in tokens:
        return "T"
    return None


class CatalogLookup:
    """Mapas en memoria del catálogo para resolver una importación."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.modules: dict[str, dict[str, Any]] = {}
        self.modules_by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.type_lookup: dict[str, str] = {}
        for row in conn.execute(
            """
            SELECT item_symbol, module_type, display_en, default_size, default_class
            FROM module_mappings
            """
        ).fetchall():
            item = {
                "item_symbol": str(row["item_symbol"]).lower(),
                "module_type": row["module_type"],
                "display_en": row["display_en"],
                "default_size": row["default_size"],
                "default_class": row["default_class"],
            }
            self.modules[item["item_symbol"]] = item
            self.modules_by_type[item["module_type"]].append(item)
            self.type_lookup[alias_slug(item["module_type"])] = item["module_type"]
            if item["display_en"]:
                self.type_lookup.setdefault(
                    alias_slug(item["display_en"]), item["module_type"]
                )

        self.blueprint_aliases: dict[tuple[str, str], str] = {}
        for row in conn.execute(
            "SELECT module_type, alias_key, blueprint_id FROM blueprint_aliases"
        ).fetchall():
            self.blueprint_aliases[(row["module_type"], row["alias_key"])] = row[
                "blueprint_id"
            ]
        self.blueprints: dict[str, dict[str, Any]] = {}
        self.blueprint_by_slug: dict[tuple[str, str], str] = {}
        for row in conn.execute(
            "SELECT id, module_type, name, max_grade FROM blueprints"
        ).fetchall():
            item = {
                "id": row["id"],
                "module_type": row["module_type"],
                "name": row["name"],
                "max_grade": row["max_grade"],
            }
            self.blueprints[row["id"]] = item
            self.blueprint_by_slug[(row["module_type"], alias_slug(row["name"]))] = row[
                "id"
            ]

        self.experimental_aliases: dict[tuple[str, str], str] = {}
        for row in conn.execute(
            "SELECT module_type, alias_key, experimental_id FROM experimental_aliases"
        ).fetchall():
            self.experimental_aliases[(row["module_type"], row["alias_key"])] = row[
                "experimental_id"
            ]
        self.experimentals: dict[str, dict[str, Any]] = {}
        self.experimental_by_slug: dict[tuple[str, str], str] = {}
        for row in conn.execute(
            "SELECT id, module_type, name FROM experimentals"
        ).fetchall():
            item = {
                "id": row["id"],
                "module_type": row["module_type"],
                "name": row["name"],
            }
            self.experimentals[row["id"]] = item
            self.experimental_by_slug[
                (row["module_type"], alias_slug(row["name"]))
            ] = row["id"]

        self.engineers_by_edid: dict[int, str] = {}
        self.engineers_by_name: dict[str, str] = {}
        for row in conn.execute(
            """
            SELECT id, ed_id, edengineer_name, journal_name, display_name
            FROM engineers
            """
        ).fetchall():
            if row["ed_id"] is not None:
                self.engineers_by_edid[int(row["ed_id"])] = row["id"]
            for field in ("journal_name", "display_name", "edengineer_name"):
                value = row[field]
                if value:
                    self.engineers_by_name[alias_slug(str(value))] = row["id"]

    def resolve_module_type(self, name: str) -> str | None:
        return self.type_lookup.get(alias_slug(name))

    def resolve_symbol_for_text(
        self,
        module_type: str,
        size: int | None,
        rating: str | None,
        mount: str | None,
    ) -> str | None:
        candidates = self.modules_by_type.get(module_type, [])
        if not candidates:
            return None
        compact_type = re.sub(r"[^a-z0-9]", "", module_type.lower())
        best_symbol: str | None = None
        best_score = -10**9
        for candidate in sorted(candidates, key=lambda item: item["item_symbol"]):
            symbol = candidate["item_symbol"]
            tokens = set(symbol.split("_"))
            score = 0
            if mount:
                mount_token = {"F": "fixed", "G": "gimbal", "T": "turret"}[mount]
                if mount_token in tokens:
                    score += 20
                elif tokens & {"fixed", "gimbal", "turret"}:
                    score -= 15
            d_size = candidate["default_size"]
            if size is not None:
                if d_size == size:
                    score += 10
                elif d_size is not None:
                    score -= 6
            if rating:
                rating_class = _RATING_TO_CLASS.get(rating.upper())
                d_class = candidate["default_class"]
                if rating_class is not None and d_class is not None:
                    if int(d_class) == rating_class:
                        score += 6
                    else:
                        score -= 2
            display = str(candidate["display_en"] or "")
            display_match = _DISPLAY_DESC_RE.search(display)
            if display_match:
                display_size = int(display_match.group(1))
                display_rating = display_match.group(2).upper()
                if size is not None and display_size == size:
                    score += 8
                if rating and display_rating == rating.upper():
                    score += 8
                display_mount = display_match.group(3)
                if mount and display_mount and display_mount.upper() == mount:
                    score += 4
            if symbol.startswith("hpt_" + compact_type):
                score += 8
            if score > best_score:
                best_score = score
                best_symbol = symbol
        return best_symbol

    def resolve_blueprint(self, module_type: str, raw: str) -> str | None:
        key = alias_slug(raw)
        keys = [key]
        if key.endswith("s"):
            keys.append(key[:-1])
        for candidate in keys:
            bp_id = self.blueprint_aliases.get((module_type, candidate))
            if not bp_id:
                bp_id = _EDSY_BLUEPRINT_ALIASES.get((module_type, candidate))
            if bp_id and bp_id in self.blueprints:
                return bp_id
        for candidate in keys:
            bp_id = self.blueprint_by_slug.get((module_type, candidate))
            if bp_id:
                return bp_id
        blueprint = self.blueprints.get(key)
        if blueprint and blueprint["module_type"] == module_type:
            return key
        prefix_matches = {
            bp_id
            for (alias_type, alias_key), bp_id in self.blueprint_aliases.items()
            if alias_type == module_type and alias_key.startswith(key + "-")
        }
        if len(prefix_matches) == 1:
            return next(iter(prefix_matches))
        slug_matches = {
            bp_id
            for (bp_type, bp_slug), bp_id in self.blueprint_by_slug.items()
            if bp_type == module_type and bp_slug.startswith(key + "-")
        }
        if len(slug_matches) == 1:
            return next(iter(slug_matches))
        return None

    def resolve_experimental(self, module_type: str, raw: str) -> str | None:
        key = alias_slug(raw)
        keys = [key]
        if key.endswith("s"):
            keys.append(key[:-1])
        for candidate in keys:
            exp_id = self.experimental_aliases.get((module_type, candidate))
            if exp_id:
                return exp_id
        for candidate in keys:
            exp_id = self.experimental_by_slug.get((module_type, candidate))
            if exp_id:
                return exp_id
        experimental = self.experimentals.get(key)
        if experimental and experimental["module_type"] == module_type:
            return key
        prefix_matches = {
            exp_id
            for (alias_type, alias_key), exp_id in self.experimental_aliases.items()
            if alias_type == module_type and alias_key.startswith(key + "-")
        }
        if len(prefix_matches) == 1:
            return next(iter(prefix_matches))
        slug_matches = {
            exp_id
            for (exp_type, exp_slug), exp_id in self.experimental_by_slug.items()
            if exp_type == module_type and exp_slug.startswith(key + "-")
        }
        if len(slug_matches) == 1:
            return next(iter(slug_matches))
        return None

    def resolve_engineer(
        self, engineer_id: Any, engineer_name: str | None
    ) -> str | None:
        if engineer_id is not None:
            text = str(engineer_id).strip()
            if text:
                try:
                    numeric = int(text)
                except ValueError:
                    numeric = None
                if numeric is not None and numeric in self.engineers_by_edid:
                    return self.engineers_by_edid[numeric]
                if numeric is None:
                    by_name = self.engineers_by_name.get(alias_slug(text))
                    if by_name:
                        return by_name
        if engineer_name:
            by_name = self.engineers_by_name.get(alias_slug(engineer_name))
            if by_name:
                return by_name
        return None


def _coerce_grade(raw: Any) -> tuple[int | None, bool]:
    """Devuelve (grado, inválido). Un grado ausente se interpreta como G1."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return 1, False
    if isinstance(raw, bool):
        return None, True
    value: int | None = None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, float):
        if raw.is_integer():
            value = int(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        match = re.fullmatch(r"[Gg]?\s*(\d+)(?:\.0+)?", text)
        if match:
            value = int(match.group(1))
    if value is None or not 1 <= value <= 5:
        return None, True
    return value, False


def _display_name(
    module_type: str | None,
    display_en: str | None,
    size: int | None,
    class_value: int | None,
    rating: str | None,
    symbol: str,
) -> str:
    if display_en and _DISPLAY_DESC_RE.search(display_en):
        return display_en
    mount = _mount_letter_from_symbol(symbol)
    if module_type and size is not None and rating:
        suffix = f"/{mount}" if mount else ""
        return f"{module_type} {size}{rating}{suffix}"
    if display_en:
        return display_en
    if module_type:
        return module_type
    del class_value
    return symbol


_PASSIVE_MODULE_PATTERNS = (
    (
        re.compile(r"^int_fueltank_size(\d+)_class(\d+)$"),
        ("Fuel Tank", "Fuel Tank"),
    ),
    (
        re.compile(r"^int_fighterbay_size(\d+)_class(\d+)$"),
        ("Fighter Hangar", "Vessel Hangar"),
    ),
    (
        re.compile(r"^int_modulereinforcement_size(\d+)_class(\d+)$"),
        ("Module Reinforcement Package", "Module Reinforcement Package"),
    ),
    (
        re.compile(r"^int_metaalloyhullreinforcement_size(\d+)_class(\d+)$"),
        (
            "Meta Alloy Hull Reinforcement Package",
            "Meta Alloy Hull Reinforcement Package",
        ),
    ),
)


def _infer_passive_module(symbol_key: str) -> dict[str, Any] | None:
    """Módulos pasivos frecuentes en EDSY que no tienen blueprint en el catálogo."""
    for pattern, (module_type, display_en) in _PASSIVE_MODULE_PATTERNS:
        match = pattern.match(symbol_key)
        if match:
            return {
                "module_type": module_type,
                "display_en": display_en,
                "default_size": int(match.group(1)),
                "default_class": int(match.group(2)),
            }
    if symbol_key == "modularcargobaydoor":
        return {
            "module_type": "Cargo Hatch",
            "display_en": "Cargo Hatch",
            "default_size": None,
            "default_class": None,
        }
    if symbol_key == "int_dockingcomputer_advanced":
        return {
            "module_type": "Docking Computer",
            "display_en": "Advanced Docking Computer",
            "default_size": 1,
            "default_class": 1,
        }
    return None


def _normalize_module(
    lookup: CatalogLookup,
    parsed: ParsedModule,
    warnings: list[str],
    unmatched: list[dict[str, Any]],
) -> dict[str, Any]:
    raw_symbol = _clean_text(parsed.item_symbol) or ""
    symbol_key = raw_symbol.lower()
    mapping = lookup.modules.get(symbol_key) or _infer_passive_module(symbol_key)
    slot = _clean_text(parsed.slot) or "Module"

    module_type: str | None = mapping["module_type"] if mapping else None
    display_en = mapping["display_en"] if mapping else None

    size = parsed.size
    class_value = parsed.module_class
    rating = parsed.rating.upper() if isinstance(parsed.rating, str) and parsed.rating else None
    if mapping:
        if size is None:
            size = mapping["default_size"]
        display_text = str(display_en or "")
        display_match = _DISPLAY_DESC_RE.search(display_text)
        if display_match:
            if size is None:
                size = int(display_match.group(1))
            if rating is None:
                rating = display_match.group(2).upper()
        if rating is None and mapping["default_class"] is not None:
            default_class = int(mapping["default_class"])
            rating = _CLASS_TO_RATING.get(default_class)
        if class_value is None:
            class_match = re.search(r"_class(\d+)$", symbol_key)
            if class_match:
                class_value = int(class_match.group(1))

    display_name = _display_name(
        module_type, display_en, size, class_value, rating, symbol_key
    )

    reasons: list[str] = []
    module_warnings: list[str] = []
    if module_type is None:
        reasons.append("unknown_module")
        module_warnings.append(f"Módulo desconocido en {slot}: {raw_symbol}")

    bp_raw = _clean_text(parsed.blueprint_symbol)
    exp_raw = _clean_text(parsed.experimental_symbol)
    has_engineering = any(
        [
            bp_raw is not None,
            exp_raw is not None,
            parsed.grade is not None,
            parsed.engineer_name is not None,
            parsed.engineer_id is not None,
        ]
    )

    blueprint_id: str | None = None
    target_grade: int | None = None
    experimental_id: str | None = None
    declared_engineer_id: str | None = None

    if has_engineering and module_type is not None:
        if bp_raw is not None:
            blueprint_id = lookup.resolve_blueprint(module_type, bp_raw)
            if blueprint_id is None:
                reasons.append("unknown_blueprint")
                module_warnings.append(
                    f"Blueprint no reconocido en {slot} ({module_type}): {bp_raw}"
                )
        else:
            reasons.append("missing_blueprint")
            module_warnings.append(f"Blueprint ausente en {slot}")

        grade, invalid_grade = _coerce_grade(parsed.grade)
        if invalid_grade:
            reasons.append("invalid_grade")
            module_warnings.append(f"Grado inválido en {slot}: {parsed.grade!r}")
        else:
            target_grade = grade

        if exp_raw is not None:
            experimental_id = lookup.resolve_experimental(module_type, exp_raw)
            if experimental_id is None:
                reasons.append("unknown_experimental")
                module_warnings.append(
                    f"Experimental no reconocido en {slot} ({module_type}): {exp_raw}"
                )

    if has_engineering and module_type is None:
        grade, invalid_grade = _coerce_grade(parsed.grade)
        if not invalid_grade:
            target_grade = grade
        else:
            module_warnings.append(f"Grado inválido en {slot}: {parsed.grade!r}")

    if parsed.engineer_id is not None or parsed.engineer_name is not None:
        declared_engineer_id = lookup.resolve_engineer(
            parsed.engineer_id, parsed.engineer_name
        )
        if declared_engineer_id is None:
            engineer_label = parsed.engineer_name or parsed.engineer_id
            module_warnings.append(
                f"Ingeniero no reconocido en {slot}: {engineer_label}"
            )

    for reason in reasons:
        unmatched.append({"slot": slot, "item_symbol": raw_symbol, "reason": reason})
    warnings.extend(module_warnings)

    raw_engineering_json: str | None = None
    if has_engineering:
        raw_engineering = parsed.raw_engineering
        if raw_engineering is None:
            raw_engineering = {
                key: value
                for key, value in (
                    ("blueprint", bp_raw),
                    ("grade", parsed.grade),
                    ("experimental", exp_raw),
                    ("engineer", parsed.engineer_name),
                    ("engineer_id", parsed.engineer_id),
                )
                if value is not None
            }
        raw_engineering_json = json.dumps(
            raw_engineering, ensure_ascii=False, separators=(",", ":")
        )

    return {
        "slot": slot,
        "item_symbol": raw_symbol,
        "module_type": module_type,
        "display_name": display_name,
        "size": size,
        "class": class_value,
        "rating": rating,
        "engineered": 1 if has_engineering else 0,
        "blueprint_id": blueprint_id,
        "blueprint_raw": bp_raw,
        "target_grade": target_grade,
        "experimental_id": experimental_id,
        "experimental_raw": exp_raw,
        "declared_engineer_id": declared_engineer_id,
        "raw_engineering_json": raw_engineering_json,
        "unmatched_reason": ",".join(reasons) if reasons else None,
    }


def _split_engineering_text(text: str | None) -> tuple[str | None, int | None, str | None]:
    if not text or not text.strip():
        return None, None, None
    blueprint: str | None = None
    grade: int | None = None
    experimental: str | None = None
    parts = [part.strip() for part in re.split(r"\s*[,;+]\s*", text) if part.strip()]
    for part in parts:
        match = _ENG_GRADE_RE.match(part)
        if match and blueprint is None:
            blueprint = match.group("bp").strip()
            grade = int(match.group("grade"))
            continue
        cleaned = re.sub(r"^\d+\s*[x×]\s*", "", part).strip()
        if experimental is None and cleaned:
            experimental = cleaned
    return blueprint, grade, experimental


def _parse_text_line(
    lookup: CatalogLookup,
    line: str,
    category: str,
) -> list[ParsedModule]:
    text = line.strip()
    if not text:
        return []
    count = 1
    count_match = _COUNT_PREFIX_RE.match(text)
    if count_match:
        count = max(1, min(int(count_match.group("count")), 100))
        text = text[count_match.end() :].strip()

    if text.lower() in lookup.modules:
        parsed = ParsedModule(slot="", item_symbol=text.lower())
        return [parsed for _ in range(count)]

    match = _TEXT_LINE_RE.match(text)
    if not match:
        parsed = ParsedModule(slot="", item_symbol=text)
        return [parsed for _ in range(count)]

    size = int(match.group("size"))
    rating = match.group("rating").upper()
    mount = match.group("mount").upper() if match.group("mount") else None
    name = match.group("name").strip()
    module_type = lookup.resolve_module_type(name)
    symbol = None
    if module_type is not None:
        symbol = lookup.resolve_symbol_for_text(module_type, size, rating, mount)
    item_symbol = symbol or text
    blueprint, grade, experimental = _split_engineering_text(match.group("eng"))
    raw_engineering: dict[str, Any] | None = None
    if blueprint or grade is not None or experimental:
        raw_engineering = {}
        if blueprint:
            raw_engineering["blueprint"] = blueprint
        if grade is not None:
            raw_engineering["grade"] = grade
        if experimental:
            raw_engineering["experimental"] = experimental

    result: list[ParsedModule] = []
    for _ in range(count):
        result.append(
            ParsedModule(
                slot="",
                item_symbol=item_symbol,
                size=size,
                rating=rating,
                blueprint_symbol=blueprint,
                grade=grade,
                experimental_symbol=experimental,
                raw_engineering=raw_engineering.copy() if raw_engineering else None,
            )
        )
    return result


def _assign_slots(
    modules: list[ParsedModule], category: str, counters: dict[str, int]
) -> None:
    for parsed in modules:
        if parsed.slot:
            continue
        if category == "hardpoint":
            prefix = {
                1: "SmallHardpoint",
                2: "MediumHardpoint",
                3: "LargeHardpoint",
                4: "HugeHardpoint",
            }.get(parsed.size or 0, "Hardpoint")
        elif category == "utility":
            prefix = "TinyHardpoint"
        elif category == "core":
            prefix = "Core"
        elif category == "optional":
            prefix = "Optional"
        else:
            prefix = "Module"
        counters[prefix] = counters.get(prefix, 0) + 1
        parsed.slot = f"{prefix}{counters[prefix]}"


def _norm_keys(obj: dict[str, Any]) -> dict[str, Any]:
    return {
        re.sub(r"[^a-z0-9]", "", str(key).lower()): value
        for key, value in obj.items()
    }


def _category_entries(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        entries: list[Any] = []
        for key, item in value.items():
            if isinstance(item, str):
                entries.append({"slot": str(key), "item": item})
            elif isinstance(item, dict):
                merged = dict(item)
                if "slot" not in {re.sub(r"[^a-z0-9]", "", str(k).lower()) for k in merged}:
                    merged["Slot"] = key
                entries.append(merged)
        return entries
    return []


def _parse_normalized_build(
    lookup: CatalogLookup, payload: Any
) -> ParsedBuild:
    if not isinstance(payload, dict):
        raise BuildImportError(
            "INVALID_PAYLOAD",
            "El JSON normalizado debe ser un objeto",
            {},
            400,
        )
    mapped = _norm_keys(payload)
    ship_raw = mapped.get("ship")
    if ship_raw is None:
        ship_raw = mapped.get("shiptype")
    ship_type = normalize_ship_type(ship_raw)
    ident_raw = mapped.get("ident")
    if ident_raw is None:
        ident_raw = mapped.get("shipident")
    ship_ident = _clean_text(ident_raw)
    name_raw = mapped.get("name")
    if name_raw is None:
        name_raw = mapped.get("shipname")
    ship_name = _clean_text(name_raw)

    modules: list[ParsedModule] = []
    counters: dict[str, int] = {}
    category_keys = [
        ("hardpoint", ("hardpoints", "hardpoint", "weapons")),
        ("utility", ("utilities", "utility")),
        ("core", ("core", "coreinternals", "coremodules")),
        ("optional", ("internal", "internals", "optional", "optionalinternals")),
    ]

    raw_modules = mapped.get("modules")
    if raw_modules is not None:
        if isinstance(raw_modules, dict):
            entries: list[Any] = []
            for slot, value in raw_modules.items():
                if isinstance(value, dict):
                    merged = dict(value)
                    if "slot" not in {
                        re.sub(r"[^a-z0-9]", "", str(k).lower()) for k in merged
                    }:
                        merged["Slot"] = slot
                    entries.append(merged)
                elif isinstance(value, str):
                    entries.append({"slot": str(slot), "item": value})
            raw_modules = entries
        if isinstance(raw_modules, list):
            parsed_group: list[ParsedModule] = []
            for index, entry in enumerate(raw_modules, start=1):
                fallback = f"Module{index}"
                if isinstance(entry, str):
                    parsed_group.extend(
                        _parse_text_line(lookup, entry, "module")
                    )
                elif isinstance(entry, dict):
                    parsed = _parse_module_entry(entry, fallback)
                    if parsed is not None:
                        parsed_group.append(parsed)
            _assign_slots(parsed_group, "module", counters)
            modules.extend(parsed_group)

    for category, keys in category_keys:
        value = None
        for key in keys:
            if key in mapped:
                value = mapped[key]
                break
        if value is None:
            continue
        parsed_group: list[ParsedModule] = []
        for entry in _category_entries(value):
            if isinstance(entry, str):
                parsed_group.extend(_parse_text_line(lookup, entry, category))
            elif isinstance(entry, dict):
                parsed = _parse_module_entry(entry, "")
                if parsed is not None:
                    parsed_group.append(parsed)
        _assign_slots(parsed_group, category, counters)
        modules.extend(parsed_group)

    if not modules:
        raise BuildImportError("EMPTY_BUILD", "La build no contiene módulos", {}, 422)
    return ParsedBuild(
        ship_type=ship_type,
        ship_ident=ship_ident,
        ship_name=ship_name,
        modules=modules,
    )


def _is_edsy_export(payload: Any) -> bool:
    entries = payload if isinstance(payload, list) else [payload]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        header = entry.get("header")
        if isinstance(header, dict):
            app_name = str(header.get("appName") or "").strip().lower()
            if app_name == "edsy":
                return True
    return False


def _parse_slef_payload(payload: Any) -> ParsedBuild:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise BuildImportError(
                "INVALID_PAYLOAD", "El SLEF no contiene JSON válido", {}, 400
            ) from exc
    build = parse_slef(payload)
    if _is_edsy_export(payload):
        build = normalize_edsy_export_build(build)
    return build


def _parse_journal_payload(payload: Any) -> ParsedBuild:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise BuildImportError(
                "INVALID_PAYLOAD", "El evento de journal no contiene JSON válido", {}, 400
            ) from exc
    return parse_journal_loadout(payload)


def _read_build_modules(
    conn: sqlite3.Connection, build_id: int
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT bm.*, b.name AS blueprint_name, e.name AS experimental_name
        FROM build_modules bm
        LEFT JOIN blueprints b ON b.id = bm.blueprint_id
        LEFT JOIN experimentals e ON e.id = bm.experimental_id
        WHERE bm.build_id = ?
        ORDER BY bm.id
        """,
        (build_id,),
    ).fetchall()
    modules = []
    for row in rows:
        engineering = None
        if row["engineered"]:
            engineering = {
                "blueprint_id": row["blueprint_id"],
                "blueprint_name": row["blueprint_name"],
                "target_grade": row["target_grade"],
                "experimental_id": row["experimental_id"],
                "experimental_name": row["experimental_name"],
                "declared_engineer_id": row["declared_engineer_id"],
            }
        modules.append(
            {
                "slot": row["slot"],
                "item_symbol": row["item_symbol"],
                "module_type": row["module_type"],
                "display_name": row["display_name"],
                "size": row["size"],
                "class": row["class"],
                "rating": row["rating"],
                "engineering": engineering,
                "unmatched_reason": row["unmatched_reason"],
            }
        )
    return modules


def _build_detail(conn: sqlite3.Connection, build_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT id, name, ship_type, ship_ident, ship_name, source_format,
               normalized_json, created_at
        FROM builds WHERE id = ?
        """,
        (build_id,),
    ).fetchone()
    if row is None:
        return None
    warnings: list[Any] = []
    unmatched: list[Any] = []
    if row["normalized_json"]:
        try:
            stored = json.loads(row["normalized_json"])
        except json.JSONDecodeError:
            stored = {}
        if isinstance(stored, dict):
            warnings = stored.get("warnings", [])
            unmatched = stored.get("unmatched", [])
    return {
        "id": row["id"],
        "name": row["name"],
        "ship_type": row["ship_type"],
        "ship_ident": row["ship_ident"],
        "ship_name": row["ship_name"],
        "source_format": row["source_format"],
        "created_at": row["created_at"],
        "modules": _read_build_modules(conn, build_id),
        "warnings": warnings,
        "unmatched": unmatched,
    }


def get_build(conn: sqlite3.Connection, build_id: int) -> dict[str, Any] | None:
    return _build_detail(conn, build_id)


def list_builds(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT b.id, b.name, b.ship_type, b.ship_ident, b.source_format,
               b.created_at, b.updated_at,
               COUNT(bm.id) AS modules_count,
               COALESCE(SUM(CASE WHEN bm.engineered = 1 THEN 1 ELSE 0 END), 0)
                   AS engineered_count
        FROM builds b
        LEFT JOIN build_modules bm ON bm.build_id = b.id
        GROUP BY b.id
        ORDER BY b.id DESC
        """
    ).fetchall()
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "ship_type": row["ship_type"],
            "ship_ident": row["ship_ident"],
            "source_format": row["source_format"],
            "modules_count": int(row["modules_count"]),
            "engineered_count": int(row["engineered_count"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]


def rename_build(
    conn: sqlite3.Connection, build_id: int, name: str
) -> dict[str, Any] | None:
    existing = conn.execute("SELECT id FROM builds WHERE id = ?", (build_id,)).fetchone()
    if existing is None:
        return None
    with conn:
        conn.execute(
            "UPDATE builds SET name = ?, updated_at = ? WHERE id = ?",
            (name, utc_now_iso(), build_id),
        )
    return _build_detail(conn, build_id)


def delete_build(conn: sqlite3.Connection, build_id: int) -> bool:
    existing = conn.execute("SELECT id FROM builds WHERE id = ?", (build_id,)).fetchone()
    if existing is None:
        return False
    with conn:
        conn.execute("DELETE FROM builds WHERE id = ?", (build_id,))
    return True


def import_build(
    conn: sqlite3.Connection,
    *,
    name: str | None,
    source_format: str,
    payload: Any,
) -> dict[str, Any]:
    if source_format not in ALLOWED_FORMATS:
        raise BuildImportError(
            "UNSUPPORTED_FORMAT",
            "Formato de importación no soportado",
            {"source_format": source_format, "allowed": sorted(ALLOWED_FORMATS)},
            422,
        )
    _ensure_payload_size(payload)

    lookup = CatalogLookup(conn)
    if source_format == "edsy_url":
        if not isinstance(payload, str):
            raise BuildImportError(
                "INVALID_PAYLOAD",
                "Para edsy_url el payload debe ser una cadena con el enlace",
                {},
                400,
            )
        text_payload = payload.strip()
        if text_payload.startswith(("{", "[")):
            try:
                json_payload = json.loads(text_payload)
            except json.JSONDecodeError as exc:
                raise BuildImportError(
                    "INVALID_PAYLOAD", "El JSON EDSY no es válido", {}, 400
                ) from exc
            parsed_build = normalize_edsy_export_build(parse_slef(json_payload))
        else:
            obj = decode_edsy_url(text_payload)
            parsed_build = normalize_edsy_export_build(parse_slef(obj))
    elif source_format == "slef":
        parsed_build = _parse_slef_payload(payload)
    elif source_format == "journal_loadout":
        parsed_build = _parse_journal_payload(payload)
    else:
        parsed_build = _parse_normalized_build(lookup, payload)

    if not parsed_build.modules:
        raise BuildImportError("EMPTY_BUILD", "La build no contiene módulos", {}, 422)

    warnings: list[str] = []
    unmatched: list[dict[str, Any]] = []
    normalized_modules = [
        _normalize_module(lookup, parsed, warnings, unmatched)
        for parsed in parsed_build.modules
    ]

    build_name = _clean_text(name)
    if build_name is None:
        build_name = parsed_build.ship_name or "Build importada"
    now = utc_now_iso()

    source_ref: str | None = None
    if source_format == "edsy_url" and isinstance(payload, str):
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        source_ref = f"edsy:{digest}"
    raw_import_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    normalized_json = json.dumps(
        {
            "ship_type": parsed_build.ship_type,
            "ship_ident": parsed_build.ship_ident,
            "ship_name": parsed_build.ship_name,
            "modules": normalized_modules,
            "warnings": warnings,
            "unmatched": unmatched,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO builds(
                name, ship_type, ship_ident, ship_name, source_format,
                source_ref, raw_import_json, normalized_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                build_name,
                parsed_build.ship_type,
                parsed_build.ship_ident,
                parsed_build.ship_name,
                source_format,
                source_ref,
                raw_import_json,
                normalized_json,
                now,
                now,
            ),
        )
        build_id = int(cursor.lastrowid)
        module_rows = [
            (
                build_id,
                module["slot"],
                module["item_symbol"],
                module["module_type"],
                module["display_name"],
                module["size"],
                module["class"],
                module["rating"],
                module["engineered"],
                module["blueprint_id"],
                module["blueprint_raw"],
                module["target_grade"],
                module["experimental_id"],
                module["experimental_raw"],
                module["declared_engineer_id"],
                module["raw_engineering_json"],
                module["unmatched_reason"],
            )
            for module in normalized_modules
        ]
        conn.executemany(
            """
            INSERT INTO build_modules(
                build_id, slot, item_symbol, module_type, display_name,
                size, class, rating, engineered, blueprint_id, blueprint_raw,
                target_grade, experimental_id, experimental_raw,
                declared_engineer_id, raw_engineering_json, unmatched_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            module_rows,
        )

    detail = _build_detail(conn, build_id)
    assert detail is not None
    return detail
