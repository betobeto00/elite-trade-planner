"""Persistencia y lectura de snapshots de estado del comandante."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.catalog_loader import alias_slug
from app.db import utc_now_iso
from app.sources import journals

MAX_SNAPSHOTS = 20
KIND_ORDER = {"raw": 0, "manufactured": 1, "encoded": 2}
JOURNALS_ERROR_META_KEY = "journals_last_error"


def record_journals_error(
    conn: sqlite3.Connection, code: str, message: str
) -> dict[str, Any]:
    payload = {"code": code, "message": message, "at": utc_now_iso()}
    with conn:
        conn.execute(
            """
            INSERT INTO meta(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (JOURNALS_ERROR_META_KEY, json.dumps(payload, ensure_ascii=False)),
        )
    return payload


def clear_journals_error(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("DELETE FROM meta WHERE key = ?", (JOURNALS_ERROR_META_KEY,))


def journals_last_error(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT value FROM meta WHERE key = ?", (JOURNALS_ERROR_META_KEY,)
    ).fetchone()
    if row is None:
        return None
    try:
        payload = json.loads(row["value"])
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def _engineer_lookup(
    conn: sqlite3.Connection,
) -> tuple[dict[int, str], dict[str, str]]:
    by_ed_id: dict[int, str] = {}
    by_name: dict[str, str] = {}
    rows = conn.execute(
        """
        SELECT id, ed_id, edengineer_name, journal_name, display_name
        FROM engineers
        """
    ).fetchall()
    for row in rows:
        engineer_id = str(row["id"])
        if row["ed_id"] is not None:
            by_ed_id[int(row["ed_id"])] = engineer_id
        for field_name in ("journal_name", "display_name", "edengineer_name"):
            value = row[field_name]
            if value:
                by_name[alias_slug(str(value))] = engineer_id
    return by_ed_id, by_name


def _module_types(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute(
        "SELECT item_symbol, module_type FROM module_mappings"
    ).fetchall()
    return {
        str(row["item_symbol"]).lower(): str(row["module_type"])
        for row in rows
    }


def insert_snapshot(
    conn: sqlite3.Connection,
    data: journals.JournalData,
    *,
    source: str,
    journal_dir: str | None,
) -> int:
    captured_at = utc_now_iso()
    active_ship_type = data.loadout.ship_type if data.loadout else None
    active_ship_ident = data.loadout.ship_ident if data.loadout else None
    active_ship_name = data.loadout.ship_name if data.loadout else None

    by_ed_id, by_name = _engineer_lookup(conn)
    module_types = _module_types(conn)

    with conn:
        cursor = conn.execute(
            """
            INSERT INTO commander_snapshots(
                captured_at, source, journal_dir, materials_at, engineers_at,
                loadout_at, active_ship_type, active_ship_ident, active_ship_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                captured_at,
                source,
                journal_dir,
                data.materials_at,
                data.engineers_at,
                data.loadout_at,
                active_ship_type,
                active_ship_ident,
                active_ship_name,
            ),
        )
        snapshot_id = int(cursor.lastrowid)

        if data.materials is not None:
            conn.executemany(
                """
                INSERT INTO commander_materials(
                    snapshot_id, material_key, category, count
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (snapshot_id, key, stock.category, stock.count)
                    for key, stock in sorted(data.materials.items())
                ],
            )

        if data.engineers:
            engineer_rows = []
            for ed_id, state in sorted(data.engineers.items()):
                engineer_id = by_ed_id.get(ed_id)
                if engineer_id is None:
                    engineer_id = by_name.get(alias_slug(state.name))
                engineer_rows.append(
                    (
                        snapshot_id,
                        ed_id,
                        engineer_id,
                        state.name,
                        state.status,
                        state.rank,
                        state.rank_progress,
                        state.raw_progress,
                    )
                )
            conn.executemany(
                """
                INSERT INTO commander_engineers(
                    snapshot_id, ed_id, engineer_id, engineer_name, status,
                    rank, rank_progress, raw_progress
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                engineer_rows,
            )

        if data.loadout is not None and data.loadout.modules:
            conn.executemany(
                """
                INSERT INTO commander_loadout_modules(
                    snapshot_id, slot, item_symbol, module_type, engineering_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        snapshot_id,
                        module.slot,
                        module.item_symbol,
                        module_types.get(module.item_symbol),
                        module.engineering_json,
                    )
                    for module in data.loadout.modules
                ],
            )

        conn.execute(
            """
            DELETE FROM commander_snapshots
            WHERE id NOT IN (
                SELECT id FROM commander_snapshots ORDER BY id DESC LIMIT ?
            )
            """,
            (MAX_SNAPSHOTS,),
        )
    return snapshot_id


def latest_snapshot_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute(
        "SELECT id FROM commander_snapshots ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return int(row["id"]) if row is not None else None


def snapshot_payload(conn: sqlite3.Connection, snapshot_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM commander_snapshots WHERE id = ?", (snapshot_id,)
    ).fetchone()
    if row is None:
        return None
    materials_count = conn.execute(
        "SELECT COUNT(*) FROM commander_materials WHERE snapshot_id = ?",
        (snapshot_id,),
    ).fetchone()[0]
    engineer_rows = conn.execute(
        """
        SELECT engineer_id, ed_id, engineer_name, status, rank, rank_progress,
               raw_progress
        FROM commander_engineers
        WHERE snapshot_id = ?
        ORDER BY ed_id
        """,
        (snapshot_id,),
    ).fetchall()
    engineers = [
        {
            "engineer_id": engineer["engineer_id"],
            "ed_id": int(engineer["ed_id"]),
            "name": engineer["engineer_name"],
            "status": engineer["status"],
            "rank": int(engineer["rank"]) if engineer["rank"] is not None else None,
            "rank_progress": (
                float(engineer["rank_progress"])
                if engineer["rank_progress"] is not None
                else None
            ),
            "raw_progress": engineer["raw_progress"],
            "in_catalog": engineer["engineer_id"] is not None,
        }
        for engineer in engineer_rows
    ]
    active_ship = None
    if any(
        row[field_name] is not None
        for field_name in (
            "active_ship_type",
            "active_ship_ident",
            "active_ship_name",
        )
    ):
        active_ship = {
            "ship_type": row["active_ship_type"],
            "ident": row["active_ship_ident"],
            "name": row["active_ship_name"],
        }
    return {
        "id": int(row["id"]),
        "captured_at": row["captured_at"],
        "source": row["source"],
        "journal_dir": row["journal_dir"],
        "materials_at": row["materials_at"],
        "engineers_at": row["engineers_at"],
        "loadout_at": row["loadout_at"],
        "active_ship": active_ship,
        "materials_count": int(materials_count),
        "engineers_count": len(engineers),
        "engineers": engineers,
    }


def latest_snapshot_payload(conn: sqlite3.Connection) -> dict[str, Any] | None:
    snapshot_id = latest_snapshot_id(conn)
    if snapshot_id is None:
        return None
    return snapshot_payload(conn, snapshot_id)


def materials_payload(conn: sqlite3.Connection, snapshot_id: int) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT cm.material_key, cm.category, cm.count,
               m.display_en, m.display_es, m.kind, m.group_name
        FROM commander_materials cm
        LEFT JOIN materials m ON m.key = cm.material_key
        WHERE cm.snapshot_id = ?
        ORDER BY cm.material_key
        """,
        (snapshot_id,),
    ).fetchall()
    materials = []
    for row in rows:
        key = str(row["material_key"])
        known = row["display_en"] is not None
        kind = row["kind"] if known and row["kind"] else row["category"]
        materials.append(
            {
                "key": key,
                "display_name": (
                    (row["display_es"] or row["display_en"]) if known else key
                ),
                "display_name_en": row["display_en"] if known else key,
                "kind": kind,
                "group": row["group_name"] if known else None,
                "count": int(row["count"]),
                "in_catalog": bool(known),
            }
        )
    materials.sort(
        key=lambda item: (
            KIND_ORDER.get(str(item.get("kind")), 99),
            str(item.get("group") or ""),
            str(item.get("key")),
        )
    )
    return {"snapshot_id": snapshot_id, "materials": materials}
