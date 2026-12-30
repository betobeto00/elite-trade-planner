"""Decodificación local de enlaces EDSY y parseo de SLEF / journal Loadout."""

from __future__ import annotations

import base64
import binascii
import gzip
import json
import re
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import unquote


class BuildImportError(Exception):
    """Error tipificado durante la decodificación/importación de una build."""

    def __init__(
        self,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.status_code = status_code


@dataclass
class ParsedModule:
    slot: str
    item_symbol: str
    size: int | None = None
    module_class: int | None = None
    rating: str | None = None
    blueprint_symbol: str | None = None
    grade: Any = None
    experimental_symbol: str | None = None
    engineer_name: str | None = None
    engineer_id: Any = None
    raw_engineering: dict[str, Any] | None = None


@dataclass
class ParsedBuild:
    ship_type: str | None = None
    ship_ident: str | None = None
    ship_name: str | None = None
    modules: list[ParsedModule] = field(default_factory=list)


SHIP_DISPLAY_TO_SYMBOL = {
    "krait mk ii": "krait_mkii",
    "krait mk2": "krait_mkii",
    "krait phantom": "krait_phantom",
    "python": "python",
    "python mk ii": "python_nx",
    "anaconda": "anaconda",
    "cobra mk iii": "cobramkiii",
    "cobra mk iv": "cobramkiv",
    "asp explorer": "asp",
    "diamondback explorer": "diamondbackxl",
    "diamondback scout": "diamondback",
    "federal corvette": "federation_corvette",
    "federal assault ship": "federal_assault_ship",
    "federal gunship": "federal_gunship",
    "imperial cutter": "cutter",
    "imperial clipper": "clipper",
    "imperial courier": "empire_courier",
    "imperial eagle": "empire_eagle",
    "eagle": "eagle",
    "sidewinder": "sidewinder",
    "hauler": "hauler",
    "adder": "adder",
    "viper mk iii": "viper",
    "viper mk iv": "viper_mkiv",
    "vulture": "vulture",
    "fer-de-lance": "fer-de-lance",
    "fer de lance": "fer-de-lance",
    "type-6 transporter": "type6",
    "type-7 transporter": "type7",
    "type-9 heavy": "type9",
    "type-10 defender": "type9_military",
    "keelback": "independant_trader",
    "orca": "orca",
    "dolphin": "dolphin",
    "beluga liner": "beluga",
    "alliance chieftain": "typex",
    "alliance challenger": "typex_2",
    "alliance crusader": "typex_3",
    "mamba": "mamba",
    "krait": "krait_mkii",
}


def normalize_ship_type(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    key = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    if key in SHIP_DISPLAY_TO_SYMBOL:
        return SHIP_DISPLAY_TO_SYMBOL[key]
    lowered = text.lower()
    if "_" in lowered and re.fullmatch(r"[a-z0-9_]+", lowered):
        return lowered
    return re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")


def _invalid_url(message: str, details: dict[str, Any] | None = None) -> BuildImportError:
    return BuildImportError("INVALID_URL", message, details, 400)


def _invalid_payload(
    message: str, details: dict[str, Any] | None = None
) -> BuildImportError:
    return BuildImportError("INVALID_PAYLOAD", message, details, 400)


def _empty_build(message: str = "La build no contiene módulos") -> BuildImportError:
    return BuildImportError("EMPTY_BUILD", message, {}, 422)


_EDSY_HASH_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-"
_EDSY_HASH_VALUES = {char: index for index, char in enumerate(_EDSY_HASH_CHARS)}
_EDSY_HASHT_CHARS = " !\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
_EDSY_HASH_DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "edsy_hash.json"
_EDSY_HASH_GROUPS = ("hardpoint", "utility", "component", "military", "internal")
_EDSY_CORE_SLOT_NAMES = (
    "Armour",
    "PowerPlant",
    "MainEngines",
    "FrameShiftDrive",
    "LifeSupport",
    "PowerDistributor",
    "Radar",
    "FuelTank",
)
_EDSY_MIN_HASH_VERSION = 15
_EDSY_MAX_HASH_VERSION = 20


@lru_cache(maxsize=1)
def _load_edsy_hash_data() -> dict[str, Any]:
    """Catálogo de IDs internos del enlace `#/L=` de EDSY (datos de eddb.js)."""
    try:
        with _EDSY_HASH_DATA_PATH.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:  # pragma: no cover - dato empaquetado
        raise _invalid_payload("No se pudo cargar el catálogo de enlaces EDSY") from exc
    return data if isinstance(data, dict) else {}


def _hash_decode(text: str) -> int:
    value = 0
    for char in text:
        value = (value << 6) | _EDSY_HASH_VALUES.get(char, 0)
    return value


def _hash_decode_text(text: str) -> str:
    result: list[str] = []
    index = 0
    while index < len(text):
        first = _EDSY_HASH_VALUES.get(text[index])
        index += 1
        if first is None:
            continue
        if first < 62:
            result.append(_EDSY_HASH_CHARS[first])
        elif first == 62:
            second = _EDSY_HASH_VALUES.get(text[index], 0) if index < len(text) else 0
            index += 1
            if second < len(_EDSY_HASHT_CHARS):
                result.append(_EDSY_HASHT_CHARS[second])
        elif first == 63:
            second = _EDSY_HASH_VALUES.get(text[index], 0) if index < len(text) else 0
            index += 1
            third = _EDSY_HASH_VALUES.get(text[index], 0) if index < len(text) else 0
            index += 1
            result.append(chr(((second << 6) | third) + 0x7F))
    return "".join(result)


def _edsy_module_symbol(ship: dict[str, Any], modules: dict[str, Any], modid: int) -> str:
    symbol = (ship.get("modules") or {}).get(str(modid))
    if not symbol:
        entry = modules.get(str(modid))
        if isinstance(entry, list) and entry:
            symbol = entry[0]
    return str(symbol or f"unknown_module_{modid}").strip().lower()


def _edsy_slot_name(ship: dict[str, Any], group: str, number: int) -> str:
    slotnames = ship.get("slotnames") or {}
    names = slotnames.get(group) if isinstance(slotnames, dict) else None
    if isinstance(names, list) and number < len(names):
        return str(names[number])
    slots = (ship.get("slots") or {}).get(group) or []
    if number >= len(slots):
        return f"{group}{number + 1}"
    size = slots[number]
    if group == "hardpoint":
        count = sum(1 for index in range(number + 1) if slots[index] == size)
        label = (
            ("Tiny", "Small", "Medium", "Large", "Huge")[size]
            if isinstance(size, int) and 0 <= size <= 4
            else "Unknown"
        )
        return f"{label}Hardpoint{count}"
    if group == "utility":
        return f"TinyHardpoint{number + 1}"
    if group == "component":
        if 0 <= number < len(_EDSY_CORE_SLOT_NAMES):
            return _EDSY_CORE_SLOT_NAMES[number]
        return f"Component{number + 1}"
    if group == "military":
        return f"Military{number + 1:02d}"
    if group == "internal":
        return f"Slot{number + 1:02d}_Size{size}"
    return f"{group}{number + 1}"


def _decode_edsy_module_hash(
    chunk: str,
    start: int,
    version: int,
    ship: dict[str, Any],
    modules: dict[str, Any],
    data: dict[str, Any],
) -> tuple[dict[str, Any], int]:
    index = start
    modid = _hash_decode(chunk[index : index + 3])
    index += 3
    slotbits = _hash_decode(chunk[index : index + 1])
    index += 1
    costed = bool(slotbits & 0x20) if version >= 15 else False
    discounted = not costed if version >= 15 else False
    engineered = bool(slotbits & 0x10)
    powered = not bool(slotbits & 0x8)
    priority = slotbits & 0x7
    if costed:
        costbits = _hash_decode(chunk[index : index + 1])
        index += 1
        index += ((costbits >> 4) & 0x3) + 2
    elif discounted:
        index += 1

    engineering: dict[str, Any] | None = None
    if engineered:
        engbits = _hash_decode(chunk[index : index + 2])
        index += 2
        blueprint_index = (engbits >> 7) & 0xF
        grade = (engbits >> 4) & 0x7
        experimental_index = engbits & 0xF
        roll = _hash_decode(chunk[index : index + 2]) / 4000.0
        index += 2
        nummods = _hash_decode(chunk[index : index + 1])
        index += 1
        index += nummods * 4

        module_entry = modules.get(str(modid))
        mtype_id = ""
        if isinstance(module_entry, list) and len(module_entry) > 1:
            mtype_id = module_entry[1]
        mtype = (data.get("mtypes") or {}).get(mtype_id) or {}
        blueprint_list = mtype.get("blueprints") or []
        experimental_list = mtype.get("expeffects") or []
        blueprint_id = (
            blueprint_list[blueprint_index - 1]
            if 0 < blueprint_index <= len(blueprint_list)
            else None
        )
        experimental_id = (
            experimental_list[experimental_index - 1]
            if 0 < experimental_index <= len(experimental_list)
            else None
        )
        engineering = {
            "Level": grade,
            "Quality": roll,
        }
        blueprint_name = (data.get("blueprints") or {}).get(blueprint_id)
        if blueprint_name:
            engineering["BlueprintName"] = blueprint_name
        experimental_name = (data.get("expeffects") or {}).get(experimental_id)
        if experimental_name:
            engineering["ExperimentalEffect"] = experimental_name
    module_obj: dict[str, Any] = {
        "Item": _edsy_module_symbol(ship, modules, modid),
        "On": powered,
        "Priority": priority,
    }
    if engineering:
        module_obj["Engineering"] = engineering
    return module_obj, index


def decode_edsy_hash(buildhash: str) -> dict[str, Any]:
    """Decodifica el hash `#/L=...` de EDSY a un objeto Loadout estilo journal."""
    if not isinstance(buildhash, str) or not buildhash.strip():
        raise _invalid_payload("El payload del enlace EDSY está vacío")
    text = re.sub(r"\s+", "", buildhash.strip())
    version = _hash_decode(text[0])
    if not _EDSY_MIN_HASH_VERSION <= version <= _EDSY_MAX_HASH_VERSION:
        raise _invalid_payload(
            "Versión de enlace EDSY no soportada; vuelve a exportar desde EDSY",
            {"version": version},
        )
    data = _load_edsy_hash_data()
    ships = data.get("ships") or {}
    modules = data.get("modules") or {}
    chunks = text[1:].split(",")

    def _chunk(index: int) -> str:
        return chunks[index] if index < len(chunks) else ""

    ship_chunk = _chunk(0)
    if len(ship_chunk) < 1:
        raise _invalid_payload("El enlace EDSY no contiene la nave")
    index = 0
    ship_id = _hash_decode(ship_chunk[index : index + 1])
    index += 1
    ship = ships.get(str(ship_id))
    if not isinstance(ship, dict):
        raise _invalid_payload("Nave desconocida en el enlace EDSY", {"ship_id": ship_id})
    if version >= 14:
        index += 1
    if version >= 15:
        if index >= len(ship_chunk):
            raise _invalid_payload("El enlace EDSY está incompleto")
        costbits = _hash_decode(ship_chunk[index : index + 1])
        index += 1
        index += ((costbits >> 4) & 0x3) + 2
    if version >= 12:
        index += 1
        index += 2
    if index > len(ship_chunk):
        raise _invalid_payload("El enlace EDSY está incompleto")

    result_modules: list[dict[str, Any]] = []
    hatch = ship_chunk[index:]
    if hatch:
        hatch_module, _ = _decode_edsy_module_hash(
            hatch, 0, version, ship, modules, data
        )
        result_modules.append({"Slot": "CargoHatch", **hatch_module})

    for group_index, group in enumerate(_EDSY_HASH_GROUPS, start=1):
        chunk = _chunk(group_index)
        j = 0
        number = 0
        while j < len(chunk):
            modid = _hash_decode(chunk[j : j + 3])
            j += 3
            if modid >= 199900:
                number += modid - 199900
                continue
            module, j = _decode_edsy_module_hash(
                chunk, j - 3, version, ship, modules, data
            )
            if j > len(chunk):
                raise _invalid_payload("El enlace EDSY está incompleto o dañado")
            slot = _edsy_slot_name(ship, group, number)
            number += 1
            result_modules.append({"Slot": slot, **module})

    name_chunk = _chunk(6) if version >= 12 else ""
    ident_chunk = _chunk(7) if version >= 12 else ""
    ship_name = _hash_decode_text(name_chunk) if name_chunk else ""
    ship_ident = _hash_decode_text(ident_chunk) if ident_chunk else ""
    return {
        "event": "Loadout",
        "Ship": ship.get("name"),
        "ShipName": ship_name,
        "ShipIdent": ship_ident,
        "Modules": result_modules,
    }


def _decode_edsy_i_payload(fragment: str) -> dict[str, Any]:
    encoded = fragment.strip()
    if not encoded:
        raise _invalid_url("El payload del enlace EDSY está vacío")

    encoded = re.sub(r"\s+", "", encoded).replace("-", "+").replace("_", "/")
    if not re.fullmatch(r"[A-Za-z0-9+/]*={0,2}", encoded):
        raise _invalid_payload("El payload EDSY no es base64 válido")
    encoded += "=" * ((-len(encoded)) % 4)

    try:
        compressed = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _invalid_payload("El payload EDSY no es base64 válido") from exc

    try:
        raw = gzip.decompress(compressed)
    except (OSError, EOFError, zlib.error):
        try:
            raw = zlib.decompress(compressed)
        except zlib.error as exc:
            raise _invalid_payload("El payload EDSY no es gzip válido") from exc

    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _invalid_payload("El payload EDSY no contiene JSON válido") from exc
    if not isinstance(obj, dict):
        raise _invalid_payload("El JSON EDSY debe ser un objeto Loadout/SLEF")
    return obj


def decode_edsy_url(url: Any) -> dict[str, Any]:
    """Decodifica un enlace EDSY `#/L=...` (actual) o `#/I=...` (antiguo)."""
    if not isinstance(url, str) or not url.strip():
        raise _invalid_url("El enlace EDSY debe ser una cadena no vacía")

    text = url.strip()
    if "#" in text:
        fragment = text.split("#", 1)[1]
    elif re.match(r"^/?[IL](?:=|%3[dD])", text):
        fragment = text
    else:
        raise _invalid_url("El enlace EDSY no contiene un fragmento #/L=... o #/I=...")

    try:
        fragment = unquote(fragment)
    except Exception as exc:  # pragma: no cover - unquote es tolerante
        raise _invalid_url("No se pudo decodificar el fragmento EDSY") from exc

    fragment = fragment.lstrip("/")
    for block in fragment.split("/"):
        if block.startswith("L="):
            return decode_edsy_hash(block[2:])
        if block.startswith("I="):
            return _decode_edsy_i_payload(block[2:])
    marker = fragment.find("L=")
    if marker >= 0:
        return decode_edsy_hash(fragment[marker + 2 :])
    marker = fragment.find("I=")
    if marker >= 0:
        return _decode_edsy_i_payload(fragment[marker + 2 :])
    raise _invalid_url("El fragmento EDSY no contiene el payload I= ni L=")


def _norm_keys(obj: dict[str, Any]) -> dict[str, Any]:
    return {
        re.sub(r"[^a-z0-9]", "", str(key).lower()): value
        for key, value in obj.items()
    }


def _first_key(mapped: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapped:
            return mapped[key]
    return None


def _parse_grade_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        match = re.fullmatch(r"[Gg]?\s*([1-5])", text)
        if match:
            return int(match.group(1))
    return value


def _parse_module_entry(entry: Any, fallback_slot: str) -> ParsedModule | None:
    if isinstance(entry, str):
        item = entry.strip().lower()
        if not item:
            return None
        return ParsedModule(slot=fallback_slot, item_symbol=item)
    if not isinstance(entry, dict):
        return None

    mapped = _norm_keys(entry)
    slot = _first_key(mapped, "slot", "slotname")
    slot_text = str(slot).strip() if slot is not None else fallback_slot
    item = _first_key(mapped, "item", "itemsymbol", "symbol", "itemname")
    if item is None or not str(item).strip():
        return None

    eng = _first_key(mapped, "engineering", "engineermods", "mods", "modifications")
    eng_map: dict[str, Any] = {}
    raw_eng: dict[str, Any] | None = None
    if isinstance(eng, dict):
        raw_eng = eng
        eng_map = _norm_keys(eng)
    elif isinstance(eng, str) and eng.strip():
        raw_eng = {"raw": eng}

    blueprint = _first_key(
        eng_map,
        "blueprintname",
        "blueprint",
        "blueprintsymbol",
        "blueprintid",
    )
    if blueprint is None:
        blueprint = _first_key(mapped, "blueprintname", "blueprint", "blueprintsymbol")
    grade = _first_key(eng_map, "level", "grade", "targetgrade")
    if grade is None:
        grade = _first_key(mapped, "level", "grade", "targetgrade")
    experimental = _first_key(
        eng_map,
        "experimentaleffect",
        "experimental",
        "experimentalsymbol",
        "effect",
    )
    if experimental is None:
        experimental = _first_key(
            mapped, "experimentaleffect", "experimental", "experimentalsymbol"
        )
    engineer_name = _first_key(eng_map, "engineer", "engineername")
    if engineer_name is None:
        engineer_name = _first_key(mapped, "engineer", "engineername")
    engineer_id = _first_key(eng_map, "engineerid")
    if engineer_id is None:
        engineer_id = _first_key(mapped, "engineerid")

    def _text_or_none(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    return ParsedModule(
        slot=slot_text or fallback_slot,
        item_symbol=str(item).strip().lower(),
        blueprint_symbol=_text_or_none(blueprint),
        grade=_parse_grade_value(grade),
        experimental_symbol=_text_or_none(experimental),
        engineer_name=_text_or_none(engineer_name),
        engineer_id=engineer_id,
        raw_engineering=raw_eng,
    )


def _read_loadout(obj: Any) -> ParsedBuild:
    if not isinstance(obj, dict):
        raise _invalid_payload("La build debe ser un objeto JSON")
    mapped = _norm_keys(obj)

    if "modules" not in mapped:
        nested = mapped.get("loadout")
        if isinstance(nested, dict) and any(
            key in nested
            for key in ("Modules", "modules", "Loadout", "loadout", "Ship", "ship")
        ):
            return _read_loadout(nested)
        nested = mapped.get("build")
        if isinstance(nested, dict):
            return _read_loadout(nested)
        nested = mapped.get("data")
        if isinstance(nested, dict):
            return _read_loadout(nested)

    ship_fields = mapped
    header = mapped.get("header")
    if isinstance(header, dict):
        header_fields = _norm_keys(header)
        if not any(
            key in ship_fields for key in ("shiptype", "ship", "shipident", "ident")
        ):
            ship_fields = {**header_fields, **ship_fields}

    ship_type = normalize_ship_type(
        _first_key(ship_fields, "shiptype", "ship")
    )
    ship_ident = _first_key(ship_fields, "shipident", "ident")
    ship_name = _first_key(ship_fields, "shipname", "name")

    raw_modules = _first_key(mapped, "modules", "loadout")
    entries: list[tuple[str, Any]] = []
    if isinstance(raw_modules, dict):
        for key, value in raw_modules.items():
            if isinstance(value, dict):
                item = dict(value)
                if not any(
                    re.sub(r"[^a-z0-9]", "", str(k).lower()) == "slot"
                    for k in item
                ):
                    item["Slot"] = key
                entries.append((str(key), item))
            else:
                entries.append((str(key), value))
    elif isinstance(raw_modules, list):
        for index, value in enumerate(raw_modules, start=1):
            entries.append((f"Module{index}", value))
    elif raw_modules is not None:
        raise _invalid_payload("El campo Modules debe ser una lista u objeto")

    modules: list[ParsedModule] = []
    for index, (fallback_slot, value) in enumerate(entries, start=1):
        parsed = _parse_module_entry(value, fallback_slot)
        if parsed is None:
            continue
        if not parsed.slot:
            parsed.slot = f"Module{index}"
        modules.append(parsed)
    if not modules:
        raise _empty_build()
    return ParsedBuild(
        ship_type=ship_type,
        ship_ident=str(ship_ident).strip() if ship_ident is not None else None,
        ship_name=str(ship_name).strip() if ship_name is not None else None,
        modules=modules,
    )


def normalize_edsy_export_build(build: ParsedBuild) -> ParsedBuild:
    """Convierte símbolos FDev de EDSY a sus nombres visibles para resolver alias."""
    data = _load_edsy_hash_data()
    blueprint_names = data.get("blueprint_names") or {}
    expeffect_names = data.get("expeffect_names") or {}
    for module in build.modules:
        if module.blueprint_symbol:
            mapped = blueprint_names.get(module.blueprint_symbol.lower())
            if mapped:
                module.blueprint_symbol = str(mapped)
        if module.experimental_symbol:
            mapped = expeffect_names.get(module.experimental_symbol.lower())
            if mapped:
                module.experimental_symbol = str(mapped)
        raw = module.raw_engineering
        if isinstance(raw, dict):
            for key in ("BlueprintName", "blueprint", "Blueprint"):
                value = raw.get(key)
                if isinstance(value, str):
                    mapped = blueprint_names.get(value.lower())
                    if mapped:
                        raw[key] = str(mapped)
            for key in ("ExperimentalEffect", "experimental", "Experimental"):
                value = raw.get(key)
                if isinstance(value, str):
                    mapped = expeffect_names.get(value.lower())
                    if mapped:
                        raw[key] = str(mapped)
    return build


def parse_slef(obj: Any) -> ParsedBuild:
    if isinstance(obj, list):
        for entry in obj:
            if not isinstance(entry, dict):
                continue
            mapped = _norm_keys(entry)
            candidate = mapped.get("data") if "data" in mapped else entry
            if not isinstance(candidate, dict):
                continue
            try:
                return _read_loadout(candidate)
            except BuildImportError as exc:
                if exc.code != "EMPTY_BUILD":
                    raise
        raise _invalid_payload("El SLEF no contiene un objeto Loadout válido")
    return _read_loadout(obj)


def parse_journal_loadout(obj: Any) -> ParsedBuild:
    if not isinstance(obj, dict):
        raise _invalid_payload("El evento Loadout debe ser un objeto JSON")
    mapped = _norm_keys(obj)
    event = mapped.get("event")
    if event is None and isinstance(mapped.get("data"), dict):
        return parse_journal_loadout(mapped["data"])
    if event is not None and str(event).strip().lower() != "loadout":
        raise _invalid_payload("El objeto de journal no es un evento Loadout")
    return _read_loadout(obj)
