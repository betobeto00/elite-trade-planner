"""Conversión del perfil CAPI de Frontier (o datos de EDMC) a eventos de journal."""

from __future__ import annotations

from typing import Any


class CapiProfileError(ValueError):
    """El JSON recibido no contiene un perfil CAPI utilizable."""


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def _unwrap_profile(payload: Any) -> dict[str, Any]:
    current = payload
    for _ in range(3):
        if not isinstance(current, dict):
            break
        if any(key in current for key in ("ship", "ships", "commander")):
            return current
        for wrapper in ("profile", "data", "cmdr_data", "capi"):
            nested = current.get(wrapper)
            if isinstance(nested, dict):
                current = nested
                break
        else:
            break
    if not isinstance(current, dict):
        raise CapiProfileError("El perfil CAPI debe ser un objeto JSON")
    return current


def _current_ship(profile: dict[str, Any]) -> dict[str, Any]:
    ship = profile.get("ship")
    if isinstance(ship, dict):
        return ship
    ships = profile.get("ships")
    commander = profile.get("commander")
    current_id = commander.get("currentShipId") if isinstance(commander, dict) else None
    if isinstance(ships, dict) and current_id is not None:
        candidate = ships.get(str(current_id))
        if isinstance(candidate, dict):
            return candidate
    if isinstance(ships, list):
        try:
            candidate = ships[int(current_id)] if current_id is not None else None
        except (TypeError, ValueError, IndexError):
            candidate = None
        if isinstance(candidate, dict):
            return candidate
    raise CapiProfileError("El perfil CAPI no incluye la nave actual")


def _special_effect(engineer: dict[str, Any]) -> str | None:
    raw = engineer.get("specialModifications")
    candidates: list[Any]
    if isinstance(raw, list):
        candidates = raw
    elif isinstance(raw, dict):
        candidates = [raw]
    else:
        candidates = [raw]
    for item in candidates:
        if isinstance(item, str):
            value = _clean_text(item)
            if value:
                return value
        elif isinstance(item, dict):
            for key in ("name", "symbol", "recipeName", "locName", "Name"):
                value = _clean_text(item.get(key))
                if value:
                    return value
    return None


def _module_entry(slot: str, raw_entry: Any) -> dict[str, Any] | None:
    if not isinstance(raw_entry, dict):
        return None
    module = raw_entry.get("module")
    if not isinstance(module, dict):
        module = raw_entry if ("name" in raw_entry or "id" in raw_entry) else None
    if not isinstance(module, dict):
        return None
    item = None
    for key in ("name", "symbol", "item", "item_symbol"):
        item = _clean_text(module.get(key))
        if item:
            break
    if not item:
        return None
    entry: dict[str, Any] = {"Slot": slot, "Item": item.lower()}
    engineer = raw_entry.get("engineer")
    if isinstance(engineer, dict):
        blueprint = None
        for key in ("recipeName", "blueprintName", "recipeLocName", "locName"):
            blueprint = _clean_text(engineer.get(key))
            if blueprint:
                break
        level = engineer.get("recipeLevel", engineer.get("level"))
        if blueprint or level is not None or _special_effect(engineer):
            engineering: dict[str, Any] = {}
            if blueprint:
                engineering["BlueprintName"] = blueprint
            if isinstance(level, int) and not isinstance(level, bool):
                engineering["Level"] = level
            engineer_name = _clean_text(engineer.get("engineerName"))
            if engineer_name:
                engineering["Engineer"] = engineer_name
            engineer_id = engineer.get("engineerId", engineer.get("engineerID"))
            if isinstance(engineer_id, int) and not isinstance(engineer_id, bool):
                engineering["EngineerID"] = engineer_id
            special = _special_effect(engineer)
            if special:
                engineering["ExperimentalEffect"] = special
            if engineering:
                entry["Engineering"] = engineering
    return entry


def profile_to_loadout_event(payload: Any) -> dict[str, Any]:
    """Convierte un perfil CAPI (`/profile` o `cmdr_data` de EDMC) en `Loadout`."""
    profile = _unwrap_profile(payload)
    ship = _current_ship(profile)
    raw_modules = ship.get("modules")
    modules: list[dict[str, Any]] = []
    seen_slots: set[str] = set()

    def add_module(slot: str, raw_entry: Any) -> None:
        cleaned_slot = _clean_text(slot)
        if not cleaned_slot or cleaned_slot.casefold() in seen_slots:
            return
        entry = _module_entry(cleaned_slot, raw_entry)
        if entry is None:
            return
        seen_slots.add(cleaned_slot.casefold())
        modules.append(entry)

    if isinstance(raw_modules, dict):
        for slot, raw_entry in raw_modules.items():
            add_module(str(slot), raw_entry)
    elif isinstance(raw_modules, list):
        for raw_entry in raw_modules:
            if not isinstance(raw_entry, dict):
                continue
            slot = raw_entry.get("Slot", raw_entry.get("slot"))
            if slot is not None:
                add_module(str(slot), raw_entry)

    if not modules:
        raise CapiProfileError("El perfil CAPI no contiene módulos de nave")

    ship_type = None
    for key in ("type", "shipType", "ship", "name"):
        ship_type = _clean_text(ship.get(key))
        if ship_type:
            break
    ship_name = _clean_text(ship.get("shipName"))
    ship_ident = _clean_text(ship.get("shipID", ship.get("shipIdent")))

    event: dict[str, Any] = {
        "event": "Loadout",
        "Ship": ship_type,
        "ShipIdent": ship_ident,
        "ShipName": ship_name,
        "Modules": modules,
    }
    timestamp = _clean_text(profile.get("timestamp"))
    if timestamp:
        event["timestamp"] = timestamp
    return event
