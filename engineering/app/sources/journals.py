"""Lector solo lectura de journals de Elite Dangerous (Materials/EngineerProgress/Loadout)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ALLOWED_STATUSES = {"unlocked", "known", "invited", "acquainted", "barred"}
CATEGORY_FIELDS = (
    ("Raw", "raw"),
    ("Manufactured", "manufactured"),
    ("Encoded", "encoded"),
)
WRAPPER_KEYS = ("materials", "engineer_progress", "loadout")


class JournalsError(Exception):
    """Error tipificado de lectura o importación de estado del comandante."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class MaterialStock:
    category: str
    count: int


@dataclass
class EngineerStateData:
    ed_id: int
    name: str
    status: str = "unknown"
    rank: int | None = None
    rank_progress: float | None = None
    raw_progress: str | None = None


@dataclass
class LoadoutModuleData:
    slot: str
    item_symbol: str
    engineering_json: str | None = None


@dataclass
class LoadoutData:
    ship_type: str | None = None
    ship_ident: str | None = None
    ship_name: str | None = None
    modules: list[LoadoutModuleData] = field(default_factory=list)


@dataclass
class JournalData:
    materials: dict[str, MaterialStock] | None = None
    materials_at: str | None = None
    engineers: dict[int, EngineerStateData] = field(default_factory=dict)
    engineers_at: str | None = None
    loadout: LoadoutData | None = None
    loadout_at: str | None = None
    journal_dir: str | None = None

    @property
    def has_data(self) -> bool:
        return (
            self.materials is not None
            or bool(self.engineers)
            or self.loadout is not None
        )


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _timestamp(event: dict[str, Any]) -> str | None:
    value = event.get("timestamp")
    if value is None:
        value = event.get("Timestamp")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _event_type(event: dict[str, Any]) -> str:
    value = event.get("event")
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _parse_materials(event: dict[str, Any]) -> dict[str, MaterialStock]:
    result: dict[str, MaterialStock] = {}
    for field_name, category in CATEGORY_FIELDS:
        items = event.get(field_name)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("Name")
            if not isinstance(name, str) or not name.strip():
                continue
            raw_count = item.get("Count")
            if isinstance(raw_count, bool):
                continue
            try:
                count = int(raw_count)
            except (TypeError, ValueError):
                continue
            key = name.strip().lower()
            result[key] = MaterialStock(category=category, count=max(0, count))
    return result


def _parse_loadout(event: dict[str, Any]) -> LoadoutData:
    ship_type = _clean_text(event.get("Ship") or event.get("ShipType"))
    ship_ident = _clean_text(event.get("ShipIdent"))
    ship_name = _clean_text(event.get("ShipName"))
    modules: list[LoadoutModuleData] = []
    raw_modules = event.get("Modules")
    if isinstance(raw_modules, list):
        seen_slots: set[str] = set()
        for entry in raw_modules:
            if not isinstance(entry, dict):
                continue
            slot = _clean_text(entry.get("Slot"))
            item = _clean_text(entry.get("Item") or entry.get("Module"))
            if slot is None or item is None or slot in seen_slots:
                continue
            seen_slots.add(slot)
            engineering = entry.get("Engineering")
            engineering_json: str | None = None
            if isinstance(engineering, dict):
                engineering_json = json.dumps(
                    engineering, ensure_ascii=False, separators=(",", ":")
                )
            modules.append(
                LoadoutModuleData(
                    slot=slot,
                    item_symbol=item.lower(),
                    engineering_json=engineering_json,
                )
            )
    return LoadoutData(
        ship_type=ship_type,
        ship_ident=ship_ident,
        ship_name=ship_name,
        modules=modules,
    )


def _clamp_rank(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        rank = int(value)
    except (TypeError, ValueError):
        return None
    if 0 <= rank <= 5:
        return rank
    return None


def _clamp_progress(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        progress = float(value)
    except (TypeError, ValueError):
        return None
    if progress < 0:
        progress = 0.0
    if progress > 100:
        progress = 100.0
    return progress


def _merge_engineer(
    states: dict[int, EngineerStateData], entry: dict[str, Any]
) -> bool:
    raw_ed_id = entry.get("EngineerID")
    if isinstance(raw_ed_id, bool):
        return False
    try:
        ed_id = int(raw_ed_id)
    except (TypeError, ValueError):
        return False
    name = _clean_text(entry.get("Engineer"))

    progress_raw = entry.get("Progress")
    progress_text = (
        progress_raw.strip()
        if isinstance(progress_raw, str) and progress_raw.strip()
        else None
    )
    rank = _clamp_rank(entry.get("Rank"))
    progress = _clamp_progress(entry.get("RankProgress"))

    existing = states.get(ed_id)
    if existing is None:
        existing = EngineerStateData(
            ed_id=ed_id,
            name=name or f"Engineer {ed_id}",
        )
    if name is not None:
        existing.name = name

    if progress_text is not None:
        mapped = progress_text.lower()
        if mapped in ALLOWED_STATUSES:
            existing.status = mapped
        existing.raw_progress = progress_text
    elif rank is not None and existing.status in ("unknown", "unlocked"):
        existing.status = "unlocked"

    if rank is not None:
        existing.rank = rank
    if progress is not None:
        existing.rank_progress = progress
    states[ed_id] = existing
    return True


def _engineer_entries(event: dict[str, Any]) -> list[dict[str, Any]]:
    entries = event.get("Engineers")
    if isinstance(entries, dict):
        return [entries]
    if isinstance(entries, list):
        return [entry for entry in entries if isinstance(entry, dict)]
    if "EngineerID" in event or "Engineer" in event:
        return [event]
    return []


def _process_events(events: list[tuple[int, dict[str, Any]]]) -> JournalData:
    data = JournalData()
    materials_candidate: tuple[str, int, dict[str, Any]] | None = None
    loadout_candidate: tuple[str, int, LoadoutData] | None = None
    engineer_events: list[tuple[str, int, dict[str, Any]]] = []

    for order, event in events:
        event_type = _event_type(event)
        if not event_type:
            continue
        timestamp = _timestamp(event)
        if event_type == "Materials":
            key = (timestamp or "", order)
            if materials_candidate is None or key >= (
                materials_candidate[0],
                materials_candidate[1],
            ):
                materials_candidate = (timestamp or "", order, event)
        elif event_type == "Loadout":
            key = (timestamp or "", order)
            if loadout_candidate is None or key >= (
                loadout_candidate[0],
                loadout_candidate[1],
            ):
                loadout_candidate = (timestamp or "", order, _parse_loadout(event))
        elif event_type == "EngineerProgress":
            engineer_events.append((timestamp or "", order, event))

    if materials_candidate is not None:
        ts, _, event = materials_candidate
        data.materials = _parse_materials(event)
        data.materials_at = ts or None
    if loadout_candidate is not None:
        ts, _, loadout = loadout_candidate
        data.loadout = loadout
        data.loadout_at = ts or None

    states: dict[int, EngineerStateData] = {}
    last_engineers_at: str | None = None
    for ts, _, event in sorted(engineer_events, key=lambda item: (item[0], item[1])):
        updated = False
        for entry in _engineer_entries(event):
            if _merge_engineer(states, entry):
                updated = True
        if updated:
            last_engineers_at = ts or None
    data.engineers = states
    data.engineers_at = last_engineers_at
    return data


def read_journals(journal_dir: str) -> JournalData:
    """Lee los journals del directorio en orden y devuelve el último estado útil."""
    path = Path(journal_dir).expanduser()
    try:
        if not path.is_dir():
            raise JournalsError(
                "JOURNAL_DIR_NOT_FOUND",
                "La carpeta de journals no existe",
            )
    except OSError as exc:
        raise JournalsError(
            "JOURNAL_DIR_NOT_FOUND",
            "La carpeta de journals no existe",
        ) from exc

    try:
        if not os.access(path, os.R_OK):
            raise JournalsError(
                "JOURNAL_DIR_NOT_READABLE",
                "La carpeta de journals no se puede leer",
            )
        files = sorted(
            (
                item
                for item in path.iterdir()
                if item.is_file()
                and item.name.startswith("Journal")
                and item.name.endswith(".log")
            ),
            key=lambda item: item.name,
        )
    except PermissionError as exc:
        raise JournalsError(
            "JOURNAL_DIR_NOT_READABLE",
            "La carpeta de journals no se puede leer",
        ) from exc
    except OSError as exc:
        raise JournalsError(
            "JOURNAL_DIR_NOT_READABLE",
            "La carpeta de journals no se puede leer",
        ) from exc

    events: list[tuple[int, dict[str, Any]]] = []
    order = 0
    for file_path in files:
        try:
            with file_path.open("r", encoding="utf-8-sig", errors="replace") as handle:
                for line in handle:
                    text = line.strip()
                    if not text:
                        continue
                    try:
                        parsed = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if (
                        isinstance(parsed, dict)
                        and isinstance(parsed.get("event"), str)
                        and parsed["event"].strip()
                    ):
                        events.append((order, parsed))
                        order += 1
        except OSError:
            continue

    data = _process_events(events)
    if not data.has_data:
        raise JournalsError(
            "NO_JOURNAL_DATA",
            "No hay datos utilizables en los journals",
        )
    data.journal_dir = str(path)
    return data


def _validate_event(event: Any) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise JournalsError(
            "INVALID_EVENT",
            "Cada evento debe ser un objeto JSON con 'event'",
        )
    event_type = event.get("event")
    if not isinstance(event_type, str) or not event_type.strip():
        raise JournalsError(
            "INVALID_EVENT",
            "Cada evento debe ser un objeto JSON con 'event'",
        )
    return event


def events_from_import_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [_validate_event(event) for event in payload]
    if not isinstance(payload, dict):
        raise JournalsError(
            "INVALID_EVENT",
            "El cuerpo debe ser un evento, una lista o un objeto con eventos",
        )
    if "events" in payload:
        events = payload["events"]
        if not isinstance(events, list):
            raise JournalsError(
                "INVALID_EVENT",
                "El campo 'events' debe ser una lista de eventos",
            )
        return [_validate_event(event) for event in events]
    if any(key in payload for key in WRAPPER_KEYS):
        collected: list[dict[str, Any]] = []
        for key in WRAPPER_KEYS:
            if key not in payload:
                continue
            value = payload[key]
            if value is None:
                continue
            if isinstance(value, list):
                collected.extend(_validate_event(event) for event in value)
            elif isinstance(value, dict):
                collected.append(_validate_event(value))
            else:
                raise JournalsError(
                    "INVALID_EVENT",
                    f"El campo '{key}' debe ser un evento o una lista de eventos",
                )
        return collected
    if "event" in payload:
        return [_validate_event(payload)]
    return []


def to_import_payload(data: JournalData) -> dict[str, Any]:
    """Convierte JournalData en un payload aceptable por /api/commander/import."""
    payload: dict[str, Any] = {}
    if data.materials is not None:
        event: dict[str, Any] = {
            "event": "Materials",
            "Raw": [],
            "Manufactured": [],
            "Encoded": [],
        }
        if data.materials_at:
            event["timestamp"] = data.materials_at
        section = {"raw": "Raw", "manufactured": "Manufactured", "encoded": "Encoded"}
        for key, stock in sorted(data.materials.items()):
            event[section.get(stock.category, "Raw")].append(
                {"Name": key, "Count": stock.count}
            )
        payload["materials"] = event

    if data.engineers:
        event = {"event": "EngineerProgress", "Engineers": []}
        if data.engineers_at:
            event["timestamp"] = data.engineers_at
        for ed_id, state in sorted(data.engineers.items()):
            entry: dict[str, Any] = {
                "Engineer": state.name,
                "EngineerID": ed_id,
                "Progress": state.raw_progress or state.status.capitalize(),
            }
            if state.rank is not None:
                entry["Rank"] = state.rank
            if state.rank_progress is not None:
                entry["RankProgress"] = state.rank_progress
            event["Engineers"].append(entry)
        payload["engineer_progress"] = event

    if data.loadout is not None:
        event = {
            "event": "Loadout",
            "Ship": data.loadout.ship_type,
            "ShipIdent": data.loadout.ship_ident,
            "ShipName": data.loadout.ship_name,
            "Modules": [],
        }
        if data.loadout_at:
            event["timestamp"] = data.loadout_at
        for module in data.loadout.modules:
            entry = {"Slot": module.slot, "Item": module.item_symbol}
            if module.engineering_json:
                try:
                    entry["Engineering"] = json.loads(module.engineering_json)
                except ValueError:
                    entry["Engineering"] = module.engineering_json
            event["Modules"].append(entry)
        payload["loadout"] = event
    return payload


def parse_import_payload(payload: Any) -> JournalData:
    events = events_from_import_payload(payload)
    if not events:
        raise JournalsError(
            "EMPTY_SNAPSHOT",
            "No hay eventos utilizables para crear el snapshot",
        )
    data = _process_events(
        [(order, event) for order, event in enumerate(events)]
    )
    if not data.has_data:
        raise JournalsError(
            "EMPTY_SNAPSHOT",
            "No hay eventos utilizables para crear el snapshot",
        )
    return data
