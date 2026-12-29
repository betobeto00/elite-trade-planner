"""Decodificación local de enlaces EDSY y parseo de SLEF / journal Loadout."""

from __future__ import annotations

import base64
import binascii
import gzip
import json
import re
import zlib
from dataclasses import dataclass, field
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


def decode_edsy_url(url: Any) -> dict[str, Any]:
    """Decodifica un enlace EDSY o su fragmento `#/I=...` a un objeto JSON."""
    if not isinstance(url, str) or not url.strip():
        raise _invalid_url("El enlace EDSY debe ser una cadena no vacía")

    text = url.strip()
    if "#" in text:
        fragment = text.split("#", 1)[1]
    elif re.match(r"^/?I(?:=|%3[dD])", text):
        fragment = text
    else:
        raise _invalid_url("El enlace EDSY no contiene un fragmento #/I=...")

    try:
        fragment = unquote(fragment)
    except Exception as exc:  # pragma: no cover - unquote es tolerante
        raise _invalid_url("No se pudo decodificar el fragmento EDSY") from exc

    fragment = fragment.lstrip("/")
    marker = fragment.find("I=")
    if marker < 0:
        raise _invalid_url("El fragmento EDSY no contiene el payload I=")
    encoded = fragment[marker + 2 :].strip()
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


def parse_slef(obj: Any) -> ParsedBuild:
    return _read_loadout(obj)


def parse_journal_loadout(obj: Any) -> ParsedBuild:
    if not isinstance(obj, dict):
        raise _invalid_payload("El evento Loadout debe ser un objeto JSON")
    mapped = _norm_keys(obj)
    event = mapped.get("event")
    if event is not None and str(event).strip().lower() != "loadout":
        raise _invalid_payload("El objeto de journal no es un evento Loadout")
    return _read_loadout(obj)
