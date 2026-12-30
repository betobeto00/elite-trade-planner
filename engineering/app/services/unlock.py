"""Estados de ingenieros, referidos, requisitos y orden de desbloqueo."""

from __future__ import annotations

import heapq
import sqlite3
from dataclasses import dataclass
from typing import Any

REFERRAL_RANK = 3
REFERRAL_PROGRESS = 33.34


@dataclass(frozen=True)
class EngineerState:
    status: str = "unknown"
    rank: int | None = None
    rank_progress: float | None = None


class EngineerStateIndex:
    def __init__(self, rows: list[sqlite3.Row] | None = None) -> None:
        self._by_engineer_id: dict[str, EngineerState] = {}
        self._by_ed_id: dict[int, EngineerState] = {}
        for row in rows or []:
            state = EngineerState(
                status=str(row["status"]),
                rank=int(row["rank"]) if row["rank"] is not None else None,
                rank_progress=(
                    float(row["rank_progress"])
                    if row["rank_progress"] is not None
                    else None
                ),
            )
            if row["engineer_id"]:
                self._by_engineer_id[str(row["engineer_id"])] = state
            self._by_ed_id[int(row["ed_id"])] = state

    def get(self, engineer_id: str, ed_id: int | None) -> EngineerState:
        state = self._by_engineer_id.get(engineer_id)
        if state is not None:
            return state
        if ed_id is not None:
            state = self._by_ed_id.get(int(ed_id))
            if state is not None:
                return state
        return EngineerState()


def load_commander_engineers(
    conn: sqlite3.Connection, snapshot_id: int
) -> EngineerStateIndex:
    rows = conn.execute(
        """
        SELECT engineer_id, ed_id, status, rank, rank_progress
        FROM commander_engineers
        WHERE snapshot_id = ?
        """,
        (snapshot_id,),
    ).fetchall()
    return EngineerStateIndex(rows)


def is_unlocked(state: EngineerState) -> bool:
    return state.status == "unlocked"


def referral_ready(state: EngineerState, threshold: float = REFERRAL_PROGRESS) -> bool | None:
    """True si el ingeniero puede invitar a otro (rango 3 + 1/3 o superior)."""
    if state.status == "unknown":
        return None
    if state.status != "unlocked":
        return False
    if state.rank is None:
        return None
    if state.rank > REFERRAL_RANK:
        return True
    if state.rank == REFERRAL_RANK:
        if state.rank_progress is None:
            return None
        return state.rank_progress >= threshold
    return False


def rank_ok_for(state: EngineerState, rank_required: int | None) -> bool:
    if rank_required is None:
        return False
    if not is_unlocked(state):
        return False
    if rank_required <= 1:
        return True
    return state.rank is not None and state.rank >= rank_required


def _format_number(value: float) -> str:
    text = f"{value:g}"
    return text


def _requirement_description(row: sqlite3.Row) -> str:
    notes = row["notes"]
    if notes:
        return str(notes)
    kind = str(row["kind"])
    target = row["target"]
    value = row["value"]
    quantity = row["quantity"]
    unit = row["unit"]
    if kind == "material_item":
        return f"Entregar {quantity} {row['item_name'] or row['item_key']}"
    if kind == "commodity":
        return f"Entregar {quantity} {row['item_name']}"
    if kind == "faction_reputation":
        return f"Reputación {value} con {target}"
    if kind == "superpower_rank":
        return f"Rango {value} en la superpotencia {target}"
    if kind == "activity_rank":
        return f"Rango de {target} {value} o superior"
    if kind == "permit":
        return f"Permiso de sistema {target}"
    if kind == "markets_visited":
        return f"Comerciar en {quantity} mercados distintos"
    if kind == "mining_tonnes":
        return f"Minar al menos {quantity} {unit or 't'}"
    if kind == "bounty_bonds":
        return f"{quantity} {unit or 'bonos'} de combate"
    if kind == "distance_ly":
        return f"Alcanzar al menos {quantity} {unit or 'ly'} desde el sistema de inicio"
    if kind == "credits":
        return f"{quantity} {unit or 'cr'}"
    if target or value:
        return f"{target or ''} {value or ''}".strip()
    return kind


def _load_catalog_engineers(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, ed_id, display_name, region, domain, source_url, verified_at,
               needs_review
        FROM engineers
        """
    ).fetchall()
    return {
        str(row["id"]): {
            "id": row["id"],
            "ed_id": row["ed_id"],
            "name": row["display_name"],
            "region": row["region"],
            "domain": row["domain"],
            "source_url": row["source_url"],
            "verified_at": row["verified_at"],
            "needs_review": bool(row["needs_review"]),
        }
        for row in rows
    }


def _load_requirements(conn: sqlite3.Connection) -> dict[str, list[sqlite3.Row]]:
    rows = conn.execute(
        """
        SELECT engineer_id, kind, target, value, quantity, unit, item_key,
               item_name, auto_detectable, mandatory, notes, sort_order,
               source_url, verified_at
        FROM engineer_requirements
        ORDER BY engineer_id, sort_order, id
        """
    ).fetchall()
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["engineer_id"]), []).append(row)
    return grouped


def _load_referrals(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT engineer_id, referrer_id, rank_required, rank_progress_required
        FROM engineer_referrals
        """
    ).fetchall()
    return {
        str(row["engineer_id"]): {
            "engineer_id": row["engineer_id"],
            "referrer_id": row["referrer_id"],
            "rank_required": int(row["rank_required"]),
            "rank_progress_required": float(row["rank_progress_required"]),
        }
        for row in rows
    }


def _load_materials(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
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


KIND_ORDER = {"raw": 0, "manufactured": 1, "encoded": 2}


def _material_sort_key(material: dict[str, Any]) -> tuple[Any, ...]:
    return (
        KIND_ORDER.get(str(material.get("kind")), 99),
        str(material.get("group") or ""),
        str(material.get("key")),
    )


def _chain_for(engineer_id: str, referrals: dict[str, dict[str, Any]]) -> list[str]:
    chain: list[str] = []
    seen: set[str] = set()
    current: str | None = engineer_id
    while current and current not in seen:
        seen.add(current)
        chain.append(current)
        referral = referrals.get(current)
        current = str(referral["referrer_id"]) if referral else None
    chain.reverse()
    return chain


def _topological_locked_order(
    locked: set[str],
    referrals: dict[str, dict[str, Any]],
    encounter_index: dict[str, int],
) -> list[str]:
    """Orden topológico estable (referidores antes que referidos)."""
    indegree: dict[str, int] = {engineer_id: 0 for engineer_id in locked}
    dependents: dict[str, list[str]] = {engineer_id: [] for engineer_id in locked}
    for engineer_id in locked:
        referral = referrals.get(engineer_id)
        if referral is None:
            continue
        referrer_id = str(referral["referrer_id"])
        if referrer_id in locked:
            indegree[engineer_id] += 1
            dependents[referrer_id].append(engineer_id)
    heap: list[tuple[int, str]] = [
        (encounter_index.get(engineer_id, 10**9), engineer_id)
        for engineer_id, degree in indegree.items()
        if degree == 0
    ]
    heapq.heapify(heap)
    ordered: list[str] = []
    while heap:
        _, engineer_id = heapq.heappop(heap)
        ordered.append(engineer_id)
        for dependent in dependents[engineer_id]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                heapq.heappush(
                    heap,
                    (encounter_index.get(dependent, 10**9), dependent),
                )
    if len(ordered) < len(locked):
        remaining = sorted(locked - set(ordered))
        ordered.extend(remaining)
    return ordered


def build_unlock_plan(
    conn: sqlite3.Connection,
    *,
    snapshot_id: int,
    states: EngineerStateIndex,
    inventory: dict[str, int],
    direct_assignments: dict[str, dict[str, Any]],
    direct_order: list[str],
) -> dict[str, Any]:
    """Construye ``engineers``, ``unlock_order`` y ``unlock_materials``."""
    catalog_engineers = _load_catalog_engineers(conn)
    requirements_by_engineer = _load_requirements(conn)
    referrals = _load_referrals(conn)
    materials_catalog = _load_materials(conn)

    # Unión de ingenieros directos + referidores transitivos, con orden estable.
    encounter: list[str] = []
    seen: set[str] = set()

    def _add(engineer_id: str) -> None:
        if engineer_id in seen:
            return
        seen.add(engineer_id)
        encounter.append(engineer_id)
        referral = referrals.get(engineer_id)
        if referral:
            _add(str(referral["referrer_id"]))

    for engineer_id in direct_order:
        _add(engineer_id)
    encounter_index = {engineer_id: index for index, engineer_id in enumerate(encounter)}
    union_ids = sorted(seen)

    def _state(engineer_id: str) -> EngineerState:
        record = catalog_engineers.get(engineer_id)
        return states.get(engineer_id, record["ed_id"] if record else None)

    unlocked_map = {engineer_id: is_unlocked(_state(engineer_id)) for engineer_id in union_ids}

    # Referidos necesarios: quien invita a un ingeniero aún no desbloqueado.
    referral_targets: dict[str, list[str]] = {}
    for engineer_id in union_ids:
        if unlocked_map[engineer_id]:
            continue
        referral = referrals.get(engineer_id)
        if referral:
            referrer_id = str(referral["referrer_id"])
            referral_targets.setdefault(referrer_id, []).append(engineer_id)

    # Orden de desbloqueo: solo no desbloqueados, topológico y estable.
    locked_ids = {engineer_id for engineer_id in union_ids if not unlocked_map[engineer_id]}
    unlock_order = _topological_locked_order(locked_ids, referrals, encounter_index)

    warnings: list[str] = []
    engineer_entries: list[dict[str, Any]] = []

    for engineer_id in union_ids:
        record = catalog_engineers.get(engineer_id)
        if record is None:
            warnings.append(f"Ingeniero sin ficha de catálogo: {engineer_id}")
            record = {
                "id": engineer_id,
                "ed_id": None,
                "name": engineer_id,
                "region": "other",
                "domain": "ship",
                "source_url": None,
                "verified_at": None,
                "needs_review": True,
            }
        state = _state(engineer_id)
        unlocked = unlocked_map[engineer_id]
        direct = direct_assignments.get(engineer_id)
        rank_required = int(direct["max_grade"]) if direct else None
        rank_current = state.rank
        rank_ok = rank_ok_for(state, rank_required)
        ready = referral_ready(state)

        required_for: list[str] = []
        if direct:
            required_for.extend(sorted(str(item) for item in direct["blueprints"]))
        for referred_id in sorted(referral_targets.get(engineer_id, [])):
            required_for.append(f"referral:{referred_id}")
        required_for = list(dict.fromkeys(required_for))

        needs_curation = record["needs_review"] and not requirements_by_engineer.get(
            engineer_id
        )

        steps: list[dict[str, Any]] = []
        if needs_curation:
            warnings.append(f"Ingeniero sin ficha curada: {engineer_id}")
        else:
            referral_row = referrals.get(engineer_id)
            if not unlocked and referral_row is not None:
                referrer_id = str(referral_row["referrer_id"])
                referrer_state = _state(referrer_id)
                referrer_ready = referral_ready(
                    referrer_state, float(referral_row["rank_progress_required"])
                )
                referrer_name = (
                    catalog_engineers.get(referrer_id, {}).get("name") or referrer_id
                )
                steps.append(
                    {
                        "kind": "referral",
                        "referrer_id": referrer_id,
                        "referrer_status": referrer_state.status,
                        "description": (
                            f"Invitación de {referrer_name} "
                            f"(rango {int(referral_row['rank_required'])} con progreso >= "
                            f"{_format_number(float(referral_row['rank_progress_required']))} % "
                            "o superior)"
                        ),
                        "status": "ok" if referrer_ready else "pending",
                    }
                )

            if not unlocked:
                for row in requirements_by_engineer.get(engineer_id, []):
                    kind = str(row["kind"])
                    if kind == "material_item":
                        quantity = int(row["quantity"] or 0)
                        item_key = str(row["item_key"] or "")
                        have = int(inventory.get(item_key, 0))
                        missing = max(0, quantity - have)
                        steps.append(
                            {
                                "kind": "material_item",
                                "description": (
                                    f"Entregar {quantity} "
                                    f"{row['item_name'] or item_key}"
                                ),
                                "item_key": item_key,
                                "item_name": row["item_name"],
                                "quantity": quantity,
                                "have": have,
                                "missing": missing,
                                "status": "ok" if missing == 0 else "missing",
                            }
                        )
                    elif kind == "commodity":
                        quantity = int(row["quantity"] or 0)
                        step: dict[str, Any] = {
                            "kind": "commodity",
                            "description": f"Entregar {quantity} {row['item_name']}",
                            "quantity": quantity,
                            "have": None,
                            "missing": None,
                            "status": "manual_check",
                        }
                        if row["notes"]:
                            step["note"] = str(row["notes"])
                        steps.append(step)
                    else:
                        steps.append(
                            {
                                "kind": kind,
                                "description": _requirement_description(row),
                                "status": "manual_check",
                            }
                        )

            # Paso de subida de rango: para aplicar grados o para poder referir.
            targets = referral_targets.get(engineer_id, [])
            referral_rank_required: int | None = None
            referral_progress_required: float | None = None
            if targets:
                referral_rank_required = max(
                    int(referrals[target]["rank_required"]) for target in targets
                )
                referral_progress_required = max(
                    float(referrals[target]["rank_progress_required"])
                    for target in targets
                    if int(referrals[target]["rank_required"]) == referral_rank_required
                )
            direct_target = (
                rank_required
                if rank_required is not None and rank_required > 1
                else None
            )
            referral_needs_rank = bool(targets) and (
                ready is not True
                or (rank_current is not None and rank_current < (referral_rank_required or 0))
            )
            direct_needs_rank = direct_target is not None and (
                not unlocked
                or rank_current is None
                or rank_current < direct_target
            )
            if direct_needs_rank or referral_needs_rank:
                target_rank = max(direct_target or 1, referral_rank_required or 1)
                target_names = ", ".join(
                    catalog_engineers.get(target, {}).get("name") or target
                    for target in sorted(targets)
                )
                if direct_needs_rank and referral_needs_rank and target_rank == direct_target:
                    description = (
                        f"{'Tras desbloquear, subir' if not unlocked else 'Subir'} "
                        f"a rango {target_rank} para aplicar G{direct_target} y "
                        f"referir a {target_names}"
                    )
                elif direct_needs_rank:
                    description = (
                        f"{'Tras desbloquear, subir' if not unlocked else 'Subir'} "
                        f"a rango {target_rank} para aplicar G{direct_target}"
                    )
                else:
                    description = (
                        f"{'Tras desbloquear, subir' if not unlocked else 'Subir'} "
                        f"a rango {target_rank} con progreso >= "
                        f"{_format_number(referral_progress_required or REFERRAL_PROGRESS)} % "
                        f"para invitar a {target_names}"
                    )
                rank_step: dict[str, Any] = {
                    "kind": "engineer_rank",
                    "description": description,
                    "rank_current": rank_current,
                    "rank_required": target_rank,
                    "status": "pending",
                }
                if referral_needs_rank and referral_progress_required is not None:
                    rank_step["rank_progress_required"] = referral_progress_required
                steps.append(rank_step)

        engineer_entries.append(
            {
                "id": engineer_id,
                "name": record["name"],
                "region": record["region"],
                "status": state.status,
                "rank_current": rank_current,
                "rank_progress": state.rank_progress,
                "rank_required": rank_required,
                "rank_ok": rank_ok,
                "referral_ready": ready,
                "required_for": required_for,
                "unlock_reachable": True,
                "unlock_chain": _chain_for(engineer_id, referrals),
                "steps": steps,
                "source_url": record["source_url"],
                "verified_at": record["verified_at"],
            }
        )

    # Materiales y mercancías de desbloqueo (solo ingenieros no desbloqueados).
    unlock_needs: dict[str, int] = {}
    unlock_engineers: dict[str, list[str]] = {}
    commodities: list[dict[str, Any]] = []
    commodity_index: dict[tuple[str, int], dict[str, Any]] = {}
    for engineer_id in unlock_order:
        for row in requirements_by_engineer.get(engineer_id, []):
            kind = str(row["kind"])
            if kind == "material_item":
                item_key = str(row["item_key"] or "")
                quantity = int(row["quantity"] or 0)
                unlock_needs[item_key] = unlock_needs.get(item_key, 0) + quantity
                engineers_list = unlock_engineers.setdefault(item_key, [])
                if engineer_id not in engineers_list:
                    engineers_list.append(engineer_id)
            elif kind == "commodity":
                quantity = int(row["quantity"] or 0)
                name = str(row["item_name"] or "")
                key = (name, quantity)
                existing = commodity_index.get(key)
                if existing is None:
                    item: dict[str, Any] = {
                        "name": name,
                        "quantity": quantity,
                        "engineers": [engineer_id],
                        "have": None,
                        "missing": None,
                        "status": "manual_check",
                    }
                    if row["notes"]:
                        item["note"] = str(row["notes"])
                    commodity_index[key] = item
                    commodities.append(item)
                elif engineer_id not in existing["engineers"]:
                    existing["engineers"].append(engineer_id)

    unlock_totals: list[dict[str, Any]] = []
    for key in sorted(unlock_needs):
        material = materials_catalog.get(
            key,
            {
                "key": key,
                "display_name": key,
                "display_name_en": key,
                "kind": "encoded",
                "group": None,
                "rarity": None,
                "origin_notes": None,
            },
        )
        needed = unlock_needs[key]
        have = int(inventory.get(key, 0))
        missing = max(0, needed - have)
        unlock_totals.append(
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
                "engineers": sorted(unlock_engineers.get(key, [])),
            }
        )
    unlock_totals.sort(
        key=lambda item: (
            KIND_ORDER.get(str(item.get("kind")), 99),
            str(item.get("group") or ""),
            str(item.get("key")),
        )
    )

    return {
        "engineers": engineer_entries,
        "unlock_order": unlock_order,
        "unlock_materials": {
            "totals": unlock_totals,
            "commodities": commodities,
        },
        "warnings": warnings,
        "summary": {
            "engineers_required": len(direct_assignments),
            "engineers_total": len(union_ids),
            "engineers_in_unlock_order": len(unlock_order),
            "engineers_locked": sum(1 for value in unlocked_map.values() if not value),
            "engineers_rank_insufficient": sum(
                1
                for engineer_id in direct_assignments
                if unlocked_map.get(engineer_id)
                and not rank_ok_for(
                    _state(engineer_id),
                    int(direct_assignments[engineer_id]["max_grade"]),
                )
            ),
            "unlock_materials_missing": sum(
                1 for item in unlock_totals if item["missing"] > 0
            ),
        },
    }
