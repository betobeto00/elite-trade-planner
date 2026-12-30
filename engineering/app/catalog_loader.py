"""Carga y aplicación del catálogo de ingeniería (seed versionado y refresh)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app import schemas

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
EXCLUDED_BLUEPRINT_TYPES = {"Unlock", "Guardian", "Human"}
ON_FOOT_TYPES = {"Suit", "Weapon"}

CURATED_FILES = [
    ("curated_engineers", "engineers.json", "engineers"),
    ("curated_modules", "modules.json", "modules"),
    ("curated_material_aliases", "material_aliases.json", "material_aliases"),
    ("curated_blueprint_aliases", "blueprint_aliases.json", "blueprint_aliases"),
    ("curated_experimental_aliases", "experimental_aliases.json", "experimental_aliases"),
]

SEED_HASH_FILES = [
    "edengineer/blueprints.json",
    "edengineer/entryData.json",
    "edengineer/VERSION.json",
    "engineers.json",
    "modules.json",
    "material_aliases.json",
    "blueprint_aliases.json",
    "experimental_aliases.json",
]


class CatalogLoadError(Exception):
    """Error de integridad al leer o validar el seed del catálogo."""


class CatalogRefreshConflict(CatalogLoadError):
    """El refresh dejaría referencias rotas en builds guardadas."""

    def __init__(self, missing_ids: list[str]):
        self.missing_ids = missing_ids
        super().__init__(
            "El nuevo catálogo elimina IDs referenciados por builds guardadas: "
            + ", ".join(missing_ids)
        )


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def alias_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def id_slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> Any:
    if not path.is_file():
        raise CatalogLoadError(f"missing_seed_file:{path.name}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise CatalogLoadError(f"invalid_json:{path.name}:{exc.msg}") from exc


def _validate_model(model, data: Any, label: str):
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise CatalogLoadError(f"invalid_schema:{label}:{exc.error_count()} errors") from exc


@dataclass
class CatalogSeed:
    materials: list[dict[str, Any]] = field(default_factory=list)
    material_aliases: list[dict[str, Any]] = field(default_factory=list)
    engineers: list[dict[str, Any]] = field(default_factory=list)
    engineer_requirements: list[dict[str, Any]] = field(default_factory=list)
    engineer_referrals: list[dict[str, Any]] = field(default_factory=list)
    blueprints: list[dict[str, Any]] = field(default_factory=list)
    blueprint_grades: list[dict[str, Any]] = field(default_factory=list)
    blueprint_ingredients: list[dict[str, Any]] = field(default_factory=list)
    blueprint_engineers: list[dict[str, Any]] = field(default_factory=list)
    experimentals: list[dict[str, Any]] = field(default_factory=list)
    experimental_ingredients: list[dict[str, Any]] = field(default_factory=list)
    experimental_engineers: list[dict[str, Any]] = field(default_factory=list)
    module_mappings: list[dict[str, Any]] = field(default_factory=list)
    blueprint_aliases: list[dict[str, Any]] = field(default_factory=list)
    experimental_aliases: list[dict[str, Any]] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    catalog_version: str = ""
    catalog_sha256: str = ""
    edengineer_version: str = ""

    @property
    def blueprint_ids(self) -> set[str]:
        return {row["id"] for row in self.blueprints}

    @property
    def experimental_ids(self) -> set[str]:
        return {row["id"] for row in self.experimentals}

    @property
    def engineer_ids(self) -> set[str]:
        return {row["id"] for row in self.engineers}

    @property
    def material_keys(self) -> set[str]:
        return {row["key"] for row in self.materials}


def _material_kind(entry: dict[str, Any]) -> tuple[str, str | None]:
    kind = str(entry.get("Kind", ""))
    group = str(entry.get("Group") or "") or None
    if kind in ("Data", "OdysseyIngredient") and (
        kind == "Data" or (group or "").lower() == "data"
    ):
        return "encoded", group
    if kind == "OdysseyIngredient":
        return "manufactured", group
    if group and (group.lower() == "raw" or group.lower().startswith("category")):
        return "raw", group
    return "manufactured", group


def _origin_notes(value: Any) -> str | None:
    if value is None:
        return None
    items = value if isinstance(value, list) else [value]
    cleaned = [str(item).strip() for item in items if str(item).strip()]
    return "; ".join(cleaned) if cleaned else None


def _build_materials(
    entry_rows: list[dict[str, Any]],
    aliases_model: schemas.MaterialAliasesFile,
    warnings: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    alias_map: dict[str, str] = {}
    for alias in aliases_model.aliases:
        alias_key = alias.alias_key.strip().lower()
        target = alias.material_key.strip().lower()
        if not alias_key or not target:
            raise CatalogLoadError("invalid_material_alias:empty_key")
        if alias_key in alias_map:
            raise CatalogLoadError(f"duplicate_material_alias:{alias_key}")
        alias_map[alias_key] = target

    materials: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    name_to_key: dict[str, str] = {}
    for entry in entry_rows:
        if not isinstance(entry, dict):
            raise CatalogLoadError("invalid_entry_data_row")
        if entry.get("Kind") not in ("Material", "Data", "OdysseyIngredient"):
            continue
        formatted = str(entry.get("FormattedName") or "").strip().lower()
        name = str(entry.get("Name") or "").strip()
        if not formatted or not name:
            raise CatalogLoadError("invalid_material_entry:missing_name")
        key = alias_map.get(formatted)
        if key is None:
            raise CatalogLoadError(f"missing_material_alias:{formatted}")
        if key in seen_keys:
            if entry.get("Kind") == "OdysseyIngredient":
                name_to_key.setdefault(name, key)
                continue
            raise CatalogLoadError(f"duplicate_material_key:{key}")
        seen_keys.add(key)
        name_to_key.setdefault(name, key)
        kind, group = _material_kind(entry)
        origin_notes = _origin_notes(entry.get("OriginDetails"))
        if origin_notes is None and entry.get("Kind") == "OdysseyIngredient":
            origin_notes = "Pioneer Supplies (asentamientos y portapasos)"
        materials.append(
            {
                "key": key,
                "edengineer_name": name,
                "display_en": name,
                "display_es": None,
                "kind": kind,
                "group_name": group,
                "rarity": entry.get("Rarity"),
                "origin_notes": origin_notes,
            }
        )

    missing_targets = sorted(set(alias_map.values()) - seen_keys)
    if missing_targets:
        raise CatalogLoadError(
            "unknown_material_alias_target:" + ",".join(missing_targets)
        )

    material_aliases: list[dict[str, Any]] = []
    for alias in sorted(aliases_model.aliases, key=lambda a: a.alias_key.lower()):
        material_aliases.append(
            {
                "alias_key": alias.alias_key.strip().lower(),
                "material_key": alias.material_key.strip().lower(),
                "note": alias.note,
            }
        )
    _ = warnings
    return materials, material_aliases, name_to_key


def _recipe_ingredients(
    row: dict[str, Any],
    material_name_to_key: dict[str, str],
    context: str,
) -> dict[str, int]:
    result: dict[str, int] = {}
    ingredients = row.get("Ingredients") or []
    if not isinstance(ingredients, list):
        raise CatalogLoadError(f"invalid_ingredients:{context}")
    for ingredient in ingredients:
        if not isinstance(ingredient, dict):
            raise CatalogLoadError(f"invalid_ingredient:{context}")
        name = str(ingredient.get("Name") or "").strip()
        if name not in material_name_to_key:
            raise CatalogLoadError(f"unknown_ingredient:{context}:{name}")
        size = ingredient.get("Size")
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
            raise CatalogLoadError(f"invalid_ingredient_size:{context}:{name}")
        key = material_name_to_key[name]
        result[key] = max(result.get(key, 0), size)
    return result


def _blueprint_rows(rows: list[Any]) -> list[dict[str, Any]]:
    accepted: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise CatalogLoadError("invalid_blueprint_row")
        engineers = row.get("Engineers") or []
        if not isinstance(engineers, list):
            raise CatalogLoadError("invalid_blueprint_engineers")
        if not engineers:
            continue
        if any(str(engineer).startswith("@") for engineer in engineers):
            continue
        if row.get("Type") in EXCLUDED_BLUEPRINT_TYPES:
            continue
        module_type = str(row.get("Type") or "").strip()
        name = str(row.get("Name") or "").strip()
        if not module_type or not name:
            raise CatalogLoadError("invalid_blueprint_row:missing_type_or_name")
        accepted.append(row)
    return accepted


def _build_blueprints_and_experimentals(
    rows: list[Any],
    material_name_to_key: dict[str, str],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    set[str],
]:
    accepted = _blueprint_rows(rows)
    bp_groups: dict[tuple[str, str], dict[str, Any]] = {}
    exp_groups: dict[tuple[str, str], dict[str, Any]] = {}
    used_engineers: set[str] = set()

    for row in accepted:
        module_type = str(row["Type"]).strip()
        name = str(row["Name"]).strip()
        on_foot = module_type in ON_FOOT_TYPES
        grade = row.get("Grade")
        if on_foot and grade is None:
            grade = 1
        engineers = [str(engineer).strip() for engineer in row.get("Engineers") or []]
        if any(not engineer for engineer in engineers):
            raise CatalogLoadError("invalid_blueprint_engineer_name")
        used_engineers.update(engineers)
        context = f"{module_type}|{name}|{grade}"
        ingredients = _recipe_ingredients(row, material_name_to_key, context)

        if grade is None and not on_foot:
            group = exp_groups.setdefault(
                (module_type, name),
                {
                    "module_type": module_type,
                    "name": name,
                    "engineers": set(),
                    "ingredients": {},
                },
            )
            group["engineers"].update(engineers)
            for key, size in ingredients.items():
                group["ingredients"][key] = max(group["ingredients"].get(key, 0), size)
        else:
            if isinstance(grade, bool) or not isinstance(grade, int) or not 1 <= grade <= 5:
                raise CatalogLoadError(f"invalid_blueprint_grade:{context}")
            group = bp_groups.setdefault(
                (module_type, name),
                {
                    "module_type": module_type,
                    "name": name,
                    "engineers": {},
                    "grades": {},
                },
            )
            if grade in group["grades"]:
                raise CatalogLoadError(f"duplicate_blueprint_grade:{context}")
            group["grades"][grade] = ingredients
            for engineer in engineers:
                group["engineers"][engineer] = max(group["engineers"].get(engineer, 0), grade)

    blueprints: list[dict[str, Any]] = []
    blueprint_grades: list[dict[str, Any]] = []
    blueprint_ingredients: list[dict[str, Any]] = []
    blueprint_engineers: list[dict[str, Any]] = []
    for (module_type, name), group in sorted(bp_groups.items()):
        blueprint_id = id_slug(f"{module_type} {name}")
        max_grade = max(group["grades"])
        blueprints.append(
            {
                "id": blueprint_id,
                "module_type": module_type,
                "name": name,
                "name_es": None,
                "domain": "on_foot" if module_type in ON_FOOT_TYPES else "ship",
                "max_grade": max_grade,
            }
        )
        for grade in sorted(group["grades"]):
            blueprint_grades.append(
                {
                    "blueprint_id": blueprint_id,
                    "grade": grade,
                    "ingredients": group["grades"][grade],
                    "engineers": sorted(group["engineers"]),
                }
            )
            for key, size in sorted(group["grades"][grade].items()):
                blueprint_ingredients.append(
                    {
                        "blueprint_id": blueprint_id,
                        "grade": grade,
                        "material_key": key,
                        "quantity": size,
                    }
                )
        for engineer, max_engineer_grade in sorted(group["engineers"].items()):
            blueprint_engineers.append(
                {
                    "blueprint_id": blueprint_id,
                    "engineer_name": engineer,
                    "max_grade": max_engineer_grade,
                }
            )

    experimentals: list[dict[str, Any]] = []
    experimental_ingredients: list[dict[str, Any]] = []
    experimental_engineers: list[dict[str, Any]] = []
    for (module_type, name), group in sorted(exp_groups.items()):
        experimental_id = id_slug(f"{module_type} {name}")
        experimentals.append(
            {
                "id": experimental_id,
                "module_type": module_type,
                "name": name,
                "name_es": None,
                "domain": "ship",
            }
        )
        for key, size in sorted(group["ingredients"].items()):
            experimental_ingredients.append(
                {
                    "experimental_id": experimental_id,
                    "material_key": key,
                    "quantity": size,
                }
            )
        for engineer in sorted(group["engineers"]):
            experimental_engineers.append(
                {
                    "experimental_id": experimental_id,
                    "engineer_name": engineer,
                }
            )

    overlap = {row["id"] for row in blueprints} & {row["id"] for row in experimentals}
    if overlap:
        raise CatalogLoadError("duplicate_recipe_ids:" + ",".join(sorted(overlap)))

    return (
        blueprints,
        blueprint_grades,
        blueprint_ingredients,
        blueprint_engineers,
        experimentals,
        experimental_ingredients,
        experimental_engineers,
        used_engineers,
    )


def _build_engineers(
    used_engineers: set[str],
    engineers_model: schemas.EngineersFile,
    material_keys: set[str],
    warnings: list[str],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    curated = {row.edengineer_name: row for row in engineers_model.engineers}
    if len(curated) != len(engineers_model.engineers):
        raise CatalogLoadError("duplicate_curated_engineer_name")

    engineer_rows: list[dict[str, Any]] = []
    requirement_rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_ed_ids: set[int] = set()

    for name in sorted(used_engineers):
        seed = curated.get(name)
        if seed is None:
            engineer_id = id_slug(name)
            if engineer_id in seen_ids:
                raise CatalogLoadError(f"duplicate_engineer_id:{engineer_id}")
            seen_ids.add(engineer_id)
            engineer_rows.append(
                {
                    "id": engineer_id,
                    "ed_id": None,
                    "edengineer_name": name,
                    "journal_name": None,
                    "display_name": name,
                    "system": None,
                    "station": None,
                    "region": "bubble",
                    "domain": "ship",
                    "discovered": None,
                    "notes": None,
                    "needs_review": 1,
                    "source_url": None,
                    "verified_at": None,
                }
            )
            warnings.append(f"missing_curation:{engineer_id}")
            continue

        engineer_id = seed.id.strip()
        if not engineer_id:
            raise CatalogLoadError(f"invalid_engineer_id:{name}")
        if engineer_id in seen_ids:
            raise CatalogLoadError(f"duplicate_engineer_id:{engineer_id}")
        seen_ids.add(engineer_id)
        if seed.ed_id is not None:
            if seed.ed_id in seen_ed_ids:
                raise CatalogLoadError(f"duplicate_engineer_ed_id:{seed.ed_id}")
            seen_ed_ids.add(seed.ed_id)

        missing_data = (
            not seed.system
            or not seed.station
            or not seed.source_url
            or not seed.verified_at
            or not seed.requirements
        )
        needs_review = bool(seed.needs_review or missing_data)
        display_name = (seed.display_name or name).strip()
        engineer_rows.append(
            {
                "id": engineer_id,
                "ed_id": seed.ed_id,
                "edengineer_name": seed.edengineer_name,
                "journal_name": seed.journal_name,
                "display_name": display_name,
                "system": seed.system,
                "station": seed.station,
                "region": seed.region,
                "domain": seed.domain,
                "discovered": seed.discovered,
                "notes": seed.notes,
                "needs_review": int(needs_review),
                "source_url": seed.source_url,
                "verified_at": seed.verified_at,
            }
        )

        for index, requirement in enumerate(seed.requirements, start=1):
            if requirement.kind == "material_item":
                if not requirement.item_key:
                    raise CatalogLoadError(
                        f"invalid_requirement:missing_item_key:{engineer_id}"
                    )
                if requirement.item_key not in material_keys:
                    raise CatalogLoadError(
                        f"invalid_requirement:unknown_material:{engineer_id}:{requirement.item_key}"
                    )
            elif requirement.item_key is not None:
                raise CatalogLoadError(
                    f"invalid_requirement:item_key_only_for_material_item:{engineer_id}"
                )
            requirement_rows.append(
                {
                    "engineer_id": engineer_id,
                    "sort_order": (
                        requirement.sort_order
                        if requirement.sort_order is not None
                        else index
                    ),
                    "kind": requirement.kind,
                    "target": requirement.target,
                    "value": requirement.value,
                    "quantity": requirement.quantity,
                    "unit": requirement.unit,
                    "item_key": requirement.item_key,
                    "item_name": requirement.item_name,
                    "auto_detectable": int(requirement.auto_detectable),
                    "mandatory": int(requirement.mandatory),
                    "notes": requirement.notes,
                    "source_url": requirement.source_url or seed.source_url,
                    "verified_at": requirement.verified_at or seed.verified_at,
                }
            )

    extra = sorted(set(curated) - used_engineers)
    for name in extra:
        warnings.append(f"unused_curated_engineer:{name}")

    referral_rows: list[dict[str, Any]] = []
    referrer_map: dict[str, str] = {}
    seen_referral_targets: set[str] = set()
    for referral in engineers_model.referrals:
        engineer_id = referral.engineer_id.strip()
        referrer_id = referral.referrer_id.strip()
        if engineer_id == referrer_id:
            raise CatalogLoadError(f"invalid_referral:self:{engineer_id}")
        if engineer_id in seen_referral_targets:
            raise CatalogLoadError(f"duplicate_referral:{engineer_id}")
        seen_referral_targets.add(engineer_id)
        if engineer_id not in seen_ids or referrer_id not in seen_ids:
            raise CatalogLoadError(
                f"invalid_referral:unknown_engineer:{engineer_id}->{referrer_id}"
            )
        if not 1 <= referral.rank_required <= 5:
            raise CatalogLoadError(f"invalid_referral_rank:{engineer_id}")
        if not 0 <= referral.rank_progress_required <= 100:
            raise CatalogLoadError(f"invalid_referral_progress:{engineer_id}")
        referrer_map[engineer_id] = referrer_id
        referral_rows.append(
            {
                "engineer_id": engineer_id,
                "referrer_id": referrer_id,
                "rank_required": referral.rank_required,
                "rank_progress_required": referral.rank_progress_required,
                "notes": referral.notes,
            }
        )
    for start in referrer_map:
        seen: set[str] = set()
        current = start
        while current in referrer_map:
            if current in seen:
                raise CatalogLoadError(f"invalid_referral:cycle:{start}")
            seen.add(current)
            current = referrer_map[current]

    return engineer_rows, requirement_rows, referral_rows


def _build_module_mappings(
    modules_model: schemas.ModuleMappingsFile,
    catalog_types: set[str],
    warnings: list[str],
) -> list[dict[str, Any]]:
    mappings: dict[str, dict[str, Any]] = {}
    for entry in modules_model.mappings:
        symbol = entry.item_symbol.strip().lower()
        if not symbol:
            raise CatalogLoadError("invalid_module_mapping:empty_symbol")
        if symbol in mappings:
            raise CatalogLoadError(f"duplicate_module_mapping:{symbol}")
        if entry.module_type not in catalog_types:
            warnings.append(f"unknown_module_type_mapping:{symbol}")
        mappings[symbol] = {
            "item_symbol": symbol,
            "module_type": entry.module_type,
            "display_en": entry.display_en,
            "display_es": entry.display_es,
            "default_size": entry.default_size,
            "default_class": entry.default_class,
            "notes": entry.notes,
        }
    mapped_types = {row["module_type"] for row in mappings.values()}
    for module_type in sorted(catalog_types - mapped_types):
        warnings.append(f"missing_module_mapping:{module_type}")
    return [mappings[key] for key in sorted(mappings)]


def _build_blueprint_aliases(
    aliases_model: schemas.BlueprintAliasesFile,
    blueprints_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for alias in aliases_model.aliases:
        module_type = alias.module_type.strip()
        alias_key = alias_slug(alias.alias_key)
        if not alias_key:
            raise CatalogLoadError("invalid_blueprint_alias:empty_alias")
        key = (module_type, alias_key)
        if key in seen:
            raise CatalogLoadError(
                f"duplicate_blueprint_alias:{module_type}:{alias_key}"
            )
        seen.add(key)
        blueprint = blueprints_by_id.get(alias.blueprint_id)
        if blueprint is None:
            raise CatalogLoadError(
                f"unknown_blueprint_alias_target:{alias.blueprint_id}"
            )
        if blueprint["module_type"] != module_type:
            raise CatalogLoadError(
                f"blueprint_alias_type_mismatch:{module_type}:{alias.alias_key}"
            )
        rows.append(
            {
                "module_type": module_type,
                "alias_key": alias_key,
                "blueprint_id": alias.blueprint_id,
                "source": alias.source,
                "notes": alias.notes,
            }
        )
    return sorted(rows, key=lambda row: (row["module_type"], row["alias_key"]))


def _build_experimental_aliases(
    aliases_model: schemas.ExperimentalAliasesFile,
    experimentals_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for alias in aliases_model.aliases:
        module_type = alias.module_type.strip()
        alias_key = alias_slug(alias.alias_key)
        if not alias_key:
            raise CatalogLoadError("invalid_experimental_alias:empty_alias")
        key = (module_type, alias_key)
        if key in seen:
            raise CatalogLoadError(
                f"duplicate_experimental_alias:{module_type}:{alias_key}"
            )
        seen.add(key)
        experimental = experimentals_by_id.get(alias.experimental_id)
        if experimental is None:
            raise CatalogLoadError(
                f"unknown_experimental_alias_target:{alias.experimental_id}"
            )
        if experimental["module_type"] != module_type:
            raise CatalogLoadError(
                f"experimental_alias_type_mismatch:{module_type}:{alias.alias_key}"
            )
        rows.append(
            {
                "module_type": module_type,
                "alias_key": alias_key,
                "experimental_id": alias.experimental_id,
                "source": alias.source,
                "notes": alias.notes,
            }
        )
    return sorted(rows, key=lambda row: (row["module_type"], row["alias_key"]))


def load_seed(data_dir: Path | str | None = None) -> CatalogSeed:
    """Lee, valida y normaliza el seed. No toca SQLite."""
    root = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    ed_dir = root / "edengineer"
    warnings: list[str] = []
    imported_at = utc_now_iso()

    raw_files = {
        "blueprints.json": (ed_dir / "blueprints.json").read_bytes()
        if (ed_dir / "blueprints.json").is_file()
        else None,
        "entryData.json": (ed_dir / "entryData.json").read_bytes()
        if (ed_dir / "entryData.json").is_file()
        else None,
    }
    if raw_files["blueprints.json"] is None:
        raise CatalogLoadError("missing_seed_file:blueprints.json")
    if raw_files["entryData.json"] is None:
        raise CatalogLoadError("missing_seed_file:entryData.json")

    blueprint_rows = _read_json(ed_dir / "blueprints.json")
    entry_rows = _read_json(ed_dir / "entryData.json")
    if not isinstance(blueprint_rows, list):
        raise CatalogLoadError("invalid_blueprints_json:expected_list")
    if not isinstance(entry_rows, list):
        raise CatalogLoadError("invalid_entry_data_json:expected_list")

    version_model = _validate_model(
        schemas.EDEngineerVersionFile,
        _read_json(ed_dir / "VERSION.json"),
        "VERSION.json",
    )
    aliases_model = _validate_model(
        schemas.MaterialAliasesFile,
        _read_json(root / "material_aliases.json"),
        "material_aliases.json",
    )
    engineers_model = _validate_model(
        schemas.EngineersFile,
        _read_json(root / "engineers.json"),
        "engineers.json",
    )
    modules_model = _validate_model(
        schemas.ModuleMappingsFile,
        _read_json(root / "modules.json"),
        "modules.json",
    )
    bp_aliases_model = _validate_model(
        schemas.BlueprintAliasesFile,
        _read_json(root / "blueprint_aliases.json"),
        "blueprint_aliases.json",
    )
    exp_aliases_model = _validate_model(
        schemas.ExperimentalAliasesFile,
        _read_json(root / "experimental_aliases.json"),
        "experimental_aliases.json",
    )

    materials, material_aliases, material_name_to_key = _build_materials(
        entry_rows, aliases_model, warnings
    )
    (
        blueprints,
        blueprint_grades,
        blueprint_ingredients,
        blueprint_engineers,
        experimentals,
        experimental_ingredients,
        experimental_engineers,
        used_engineers,
    ) = _build_blueprints_and_experimentals(blueprint_rows, material_name_to_key)

    engineer_rows, requirement_rows, referral_rows = _build_engineers(
        used_engineers,
        engineers_model,
        {row["key"] for row in materials},
        warnings,
    )
    engineer_id_by_name = {
        row["edengineer_name"]: row["id"] for row in engineer_rows
    }
    for row in blueprint_engineers:
        row["engineer_id"] = engineer_id_by_name[row.pop("engineer_name")]
    for row in experimental_engineers:
        row["engineer_id"] = engineer_id_by_name[row.pop("engineer_name")]

    catalog_types = {row["module_type"] for row in blueprints} | {
        row["module_type"] for row in experimentals
    }
    module_mappings = _build_module_mappings(modules_model, catalog_types, warnings)

    blueprints_by_id = {row["id"]: row for row in blueprints}
    experimentals_by_id = {row["id"]: row for row in experimentals}
    blueprint_aliases = _build_blueprint_aliases(
        bp_aliases_model, blueprints_by_id
    )
    experimental_aliases = _build_experimental_aliases(
        exp_aliases_model, experimentals_by_id
    )

    source_files = [
        ("edengineer", "edengineer", version_model.commit or version_model.version),
        (
            "curated_engineers",
            "engineers.json",
            engineers_model.verified_at or engineers_model.version,
        ),
        ("curated_modules", "modules.json", modules_model.version),
        ("curated_material_aliases", "material_aliases.json", aliases_model.version),
        ("curated_blueprint_aliases", "blueprint_aliases.json", bp_aliases_model.version),
        ("curated_experimental_aliases", "experimental_aliases.json", exp_aliases_model.version),
    ]
    sources: list[dict[str, Any]] = []
    ed_combined = _sha256_bytes(
        raw_files["blueprints.json"] + b"\0" + raw_files["entryData.json"]
    )
    for source, file_name, version in source_files:
        if source == "edengineer":
            sha = ed_combined
            source_version = version
        else:
            file_bytes = (root / file_name).read_bytes()
            sha = _sha256_bytes(file_bytes)
            source_version = version or imported_at
        sources.append(
            {
                "source": source,
                "version": source_version,
                "sha256": sha,
                "imported_at": imported_at,
            }
        )

    catalog_hasher = hashlib.sha256()
    for relative in SEED_HASH_FILES:
        path = root / relative
        if not path.is_file():
            raise CatalogLoadError(f"missing_seed_file:{relative}")
        catalog_hasher.update(relative.encode("utf-8"))
        catalog_hasher.update(b"\0")
        catalog_hasher.update(path.read_bytes())

    catalog_version = (
        version_model.version
        or version_model.commit
        or version_model.downloaded_at
        or imported_at
    )
    edengineer_version = (
        f"commit/{version_model.commit}"
        if version_model.commit
        else (version_model.version or "unknown")
    )

    return CatalogSeed(
        materials=materials,
        material_aliases=material_aliases,
        engineers=engineer_rows,
        engineer_requirements=requirement_rows,
        engineer_referrals=referral_rows,
        blueprints=blueprints,
        blueprint_grades=blueprint_grades,
        blueprint_ingredients=blueprint_ingredients,
        blueprint_engineers=blueprint_engineers,
        experimentals=experimentals,
        experimental_ingredients=experimental_ingredients,
        experimental_engineers=experimental_engineers,
        module_mappings=module_mappings,
        blueprint_aliases=blueprint_aliases,
        experimental_aliases=experimental_aliases,
        sources=sources,
        warnings=sorted(set(warnings)),
        catalog_version=str(catalog_version),
        catalog_sha256=catalog_hasher.hexdigest(),
        edengineer_version=edengineer_version,
    )


def _delete_missing(conn, table: str, key_column: str, ids: list[str]) -> None:
    if not ids:
        conn.execute(f"DELETE FROM {table}")
        return
    placeholders = ",".join("?" for _ in ids)
    conn.execute(
        f"DELETE FROM {table} WHERE {key_column} NOT IN ({placeholders})", ids
    )


def check_external_references(conn, seed: CatalogSeed) -> list[str]:
    referenced: dict[str, set[str]] = {
        "blueprints": set(),
        "experimentals": set(),
        "engineers": set(),
    }
    queries = [
        ("blueprint_id", "blueprints"),
        ("experimental_id", "experimentals"),
        ("declared_engineer_id", "engineers"),
    ]
    for column, key in queries:
        rows = conn.execute(
            f"SELECT DISTINCT {column} FROM build_modules WHERE {column} IS NOT NULL"
        ).fetchall()
        referenced[key].update(str(row[0]) for row in rows if row[0] is not None)

    def _collect_plan_refs(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, str) and key in (
                    "blueprint_id",
                    "experimental_id",
                    "engineer_id",
                    "referrer_id",
                    "declared_engineer_id",
                ):
                    if key == "blueprint_id":
                        referenced["blueprints"].add(value)
                    elif key == "experimental_id":
                        referenced["experimentals"].add(value)
                    else:
                        referenced["engineers"].add(value)
                elif key in (
                    "unlock_order",
                    "engineer_ids",
                    "referenced_engineer_ids",
                ) and isinstance(value, list):
                    referenced["engineers"].update(
                        str(item) for item in value if isinstance(item, str)
                    )
                else:
                    _collect_plan_refs(value)
        elif isinstance(node, list):
            for item in node:
                _collect_plan_refs(item)

    for row in conn.execute("SELECT result_json FROM plan_runs").fetchall():
        try:
            parsed = json.loads(row[0])
        except (TypeError, json.JSONDecodeError):
            continue
        _collect_plan_refs(parsed)

    known = {
        "blueprints": seed.blueprint_ids,
        "experimentals": seed.experimental_ids,
        "engineers": seed.engineer_ids,
    }
    missing: set[str] = set()
    for key, refs in referenced.items():
        missing.update(ref for ref in refs if ref not in known[key])
    return sorted(missing)


def apply_seed(conn, seed: CatalogSeed) -> None:
    """Aplica el seed en una sola transacción. No abre conexión ni hace commit."""
    missing = check_external_references(conn, seed)
    if missing:
        raise CatalogRefreshConflict(missing)

    conn.execute("DELETE FROM material_aliases")
    conn.execute("DELETE FROM blueprint_ingredients")
    conn.execute("DELETE FROM blueprint_engineers")
    conn.execute("DELETE FROM blueprint_grades")
    conn.execute("DELETE FROM experimental_ingredients")
    conn.execute("DELETE FROM experimental_engineers")
    conn.execute("DELETE FROM blueprint_aliases")
    conn.execute("DELETE FROM experimental_aliases")
    conn.execute("DELETE FROM engineer_requirements")
    conn.execute("DELETE FROM engineer_referrals")
    conn.execute("DELETE FROM module_mappings")

    conn.executemany(
            """
            INSERT INTO materials
                (key, edengineer_name, display_en, display_es, kind, group_name,
                 rarity, origin_notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                edengineer_name = excluded.edengineer_name,
                display_en = excluded.display_en,
                display_es = excluded.display_es,
                kind = excluded.kind,
                group_name = excluded.group_name,
                rarity = excluded.rarity,
                origin_notes = excluded.origin_notes
            """,
        [
            (
                row["key"],
                row["edengineer_name"],
                row["display_en"],
                row["display_es"],
                row["kind"],
                row["group_name"],
                row["rarity"],
                row["origin_notes"],
            ) for row in seed.materials
        ],
    )
    conn.executemany(
            """
            INSERT INTO engineers
                (id, ed_id, edengineer_name, journal_name, display_name, system,
                 station, region, domain, discovered, notes, needs_review,
                 source_url, verified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                ed_id = excluded.ed_id,
                edengineer_name = excluded.edengineer_name,
                journal_name = excluded.journal_name,
                display_name = excluded.display_name,
                system = excluded.system,
                station = excluded.station,
                region = excluded.region,
                domain = excluded.domain,
                discovered = excluded.discovered,
                notes = excluded.notes,
                needs_review = excluded.needs_review,
                source_url = excluded.source_url,
                verified_at = excluded.verified_at
            """,
        [
            (
                row["id"],
                row["ed_id"],
                row["edengineer_name"],
                row["journal_name"],
                row["display_name"],
                row["system"],
                row["station"],
                row["region"],
                row["domain"],
                row["discovered"],
                row["notes"],
                row["needs_review"],
                row["source_url"],
                row["verified_at"],
            ) for row in seed.engineers
        ],
    )
    conn.executemany(
            """
            INSERT INTO blueprints
                (id, module_type, name, name_es, domain, max_grade)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                module_type = excluded.module_type,
                name = excluded.name,
                name_es = excluded.name_es,
                domain = excluded.domain,
                max_grade = excluded.max_grade
            """,
        [
            (
                row["id"],
                row["module_type"],
                row["name"],
                row["name_es"],
                row["domain"],
                row["max_grade"],
            ) for row in seed.blueprints
        ],
    )
    conn.executemany(
            """
            INSERT INTO experimentals
                (id, module_type, name, name_es, domain)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                module_type = excluded.module_type,
                name = excluded.name,
                name_es = excluded.name_es,
                domain = excluded.domain
            """,
        [
            (
                row["id"],
                row["module_type"],
                row["name"],
                row["name_es"],
                row["domain"],
            ) for row in seed.experimentals
        ],
    )

    _delete_missing(conn, "materials", "key", [row["key"] for row in seed.materials])
    _delete_missing(conn, "engineers", "id", [row["id"] for row in seed.engineers])
    _delete_missing(conn, "blueprints", "id", [row["id"] for row in seed.blueprints])
    _delete_missing(
        conn, "experimentals", "id", [row["id"] for row in seed.experimentals]
    )

    conn.executemany(
            "INSERT INTO material_aliases (alias_key, material_key, note) VALUES (?, ?, ?)",
        [
            (row["alias_key"], row["material_key"], row["note"]) for row in seed.material_aliases
        ],
    )
    conn.executemany(
            "INSERT INTO blueprint_grades (blueprint_id, grade) VALUES (?, ?)",
        [
            (row["blueprint_id"], row["grade"]) for row in seed.blueprint_grades
        ],
    )
    conn.executemany(
            """
            INSERT INTO blueprint_ingredients
                (blueprint_id, grade, material_key, quantity)
            VALUES (?, ?, ?, ?)
            """,
        [
            (
                row["blueprint_id"],
                row["grade"],
                row["material_key"],
                row["quantity"],
            ) for row in seed.blueprint_ingredients
        ],
    )
    conn.executemany(
            """
            INSERT INTO blueprint_engineers
                (blueprint_id, engineer_id, max_grade)
            VALUES (?, ?, ?)
            """,
        [
            (row["blueprint_id"], row["engineer_id"], row["max_grade"])
            for row in seed.blueprint_engineers
        ],
    )
    conn.executemany(
            """
            INSERT INTO experimental_ingredients
                (experimental_id, material_key, quantity)
            VALUES (?, ?, ?)
            """,
        [
            (
                row["experimental_id"],
                row["material_key"],
                row["quantity"],
            ) for row in seed.experimental_ingredients
        ],
    )
    conn.executemany(
            """
            INSERT INTO experimental_engineers (experimental_id, engineer_id)
            VALUES (?, ?)
            """,
        [
            (row["experimental_id"], row["engineer_id"]) for row in seed.experimental_engineers
        ],
    )
    conn.executemany(
            """
            INSERT INTO blueprint_aliases
                (module_type, alias_key, blueprint_id, source, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
        [
            (
                row["module_type"],
                row["alias_key"],
                row["blueprint_id"],
                row["source"],
                row["notes"],
            ) for row in seed.blueprint_aliases
        ],
    )
    conn.executemany(
            """
            INSERT INTO experimental_aliases
                (module_type, alias_key, experimental_id, source, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
        [
            (
                row["module_type"],
                row["alias_key"],
                row["experimental_id"],
                row["source"],
                row["notes"],
            ) for row in seed.experimental_aliases
        ],
    )
    conn.executemany(
            """
            INSERT INTO engineer_requirements
                (engineer_id, sort_order, kind, target, value, quantity, unit,
                 item_key, item_name, auto_detectable, mandatory, notes,
                 source_url, verified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
        [
            (
                row["engineer_id"],
                row["sort_order"],
                row["kind"],
                row["target"],
                row["value"],
                row["quantity"],
                row["unit"],
                row["item_key"],
                row["item_name"],
                row["auto_detectable"],
                row["mandatory"],
                row["notes"],
                row["source_url"],
                row["verified_at"],
            ) for row in seed.engineer_requirements
        ],
    )
    conn.executemany(
            """
            INSERT INTO engineer_referrals
                (engineer_id, referrer_id, rank_required, rank_progress_required, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
        [
            (
                row["engineer_id"],
                row["referrer_id"],
                row["rank_required"],
                row["rank_progress_required"],
                row["notes"],
            ) for row in seed.engineer_referrals
        ],
    )
    conn.executemany(
            """
            INSERT INTO module_mappings
                (item_symbol, module_type, display_en, display_es, default_size,
                 default_class, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
        [
            (
                row["item_symbol"],
                row["module_type"],
                row["display_en"],
                row["display_es"],
                row["default_size"],
                row["default_class"],
                row["notes"],
            ) for row in seed.module_mappings
        ],
    )

    conn.execute("DELETE FROM catalog_sources")
    conn.executemany(
            """
            INSERT INTO catalog_sources (source, version, sha256, imported_at)
            VALUES (?, ?, ?, ?)
            """,
        [
            (row["source"], row["version"], row["sha256"], row["imported_at"])
            for row in seed.sources
        ],
    )

    meta_values = {
        "catalog_version": seed.catalog_version,
        "catalog_sha256": seed.catalog_sha256,
        "catalog_imported_at": utc_now_iso(),
        "catalog_warnings": json.dumps(seed.warnings, ensure_ascii=False),
    }
    for key, value in meta_values.items():
        conn.execute(
            """
            INSERT INTO meta (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )


def catalog_counts(conn, *, include_children: bool = True) -> dict[str, int]:
    counts = {
        "materials": conn.execute("SELECT COUNT(*) FROM materials").fetchone()[0],
        "blueprints": conn.execute("SELECT COUNT(*) FROM blueprints").fetchone()[0],
        "blueprint_grades": conn.execute(
            "SELECT COUNT(*) FROM blueprint_grades"
        ).fetchone()[0],
        "experimentals": conn.execute("SELECT COUNT(*) FROM experimentals").fetchone()[0],
        "engineers": conn.execute("SELECT COUNT(*) FROM engineers").fetchone()[0],
        "module_mappings": conn.execute(
            "SELECT COUNT(*) FROM module_mappings"
        ).fetchone()[0],
    }
    if include_children:
        child_tables = [
            "material_aliases",
            "blueprint_ingredients",
            "blueprint_engineers",
            "experimental_ingredients",
            "experimental_engineers",
            "engineer_requirements",
            "engineer_referrals",
            "blueprint_aliases",
            "experimental_aliases",
        ]
        for table in child_tables:
            counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    return counts


def catalog_status(conn) -> dict[str, Any]:
    meta = {
        row["key"]: row["value"]
        for row in conn.execute("SELECT key, value FROM meta").fetchall()
    }
    warnings_raw = meta.get("catalog_warnings")
    warnings: list[str] = []
    if warnings_raw:
        try:
            loaded = json.loads(warnings_raw)
            if isinstance(loaded, list):
                warnings = [str(item) for item in loaded]
        except json.JSONDecodeError:
            warnings = ["invalid_catalog_warnings_meta"]
    sources = [
        dict(row)
        for row in conn.execute(
            """
            SELECT source, version, sha256, imported_at
            FROM catalog_sources ORDER BY source
            """
        ).fetchall()
    ]
    sources.sort(
        key=lambda row: (0 if row["source"] == "edengineer" else 1, row["source"])
    )
    counts = catalog_counts(conn, include_children=False)
    return {
        "catalog_version": meta.get("catalog_version"),
        "catalog_sha256": meta.get("catalog_sha256"),
        "catalog_imported_at": meta.get("catalog_imported_at"),
        "sources": sources,
        "counts": counts,
        "warnings": warnings,
    }


def run_catalog_load(conn, data_dir: Path | str | None = None) -> dict[str, Any]:
    seed = load_seed(data_dir)
    with conn:
        apply_seed(conn, seed)
    return catalog_status(conn)


def ensure_catalog_loaded(data_dir: Path | str | None = None) -> bool:
    """Carga el seed si la BD no tiene catálogo o si el seed cambió."""
    from app.db import connection, ensure_db

    ensure_db()
    seed = load_seed(data_dir)
    with connection() as conn:
        meta_rows = {
            str(row["key"]): str(row["value"])
            for row in conn.execute(
                "SELECT key, value FROM meta "
                "WHERE key IN ('catalog_version', 'catalog_sha256')"
            ).fetchall()
        }
        if meta_rows.get("catalog_version"):
            counts = catalog_counts(conn, include_children=False)
            if (
                counts["materials"] > 0
                and counts["engineers"] > 0
                and meta_rows.get("catalog_sha256") == seed.catalog_sha256
            ):
                return False
        with conn:
            apply_seed(conn, seed)
        return True
