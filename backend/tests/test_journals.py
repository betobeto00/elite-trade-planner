"""Tests del lector de journals: backfill, cursores, Status.json y sanitización."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.db import connection, ensure_db
from app.sources.journals import (
    reset_status_cache,
    scan_journals,
    scan_status_file,
)

CMDR = "TAJAPERRO"
SYSTEM_ID = 3382588642010
STATION_MARKET_ID = 3515448576


def iso_ago(**kwargs) -> str:
    moment = (datetime.now(UTC) - timedelta(**kwargs)).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


def write_journal(path: Path, events: list[dict], *, append: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    with path.open(mode, encoding="utf-8", newline="\n") as handle:
        for event in events:
            handle.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")


def loadout_events(ts: str) -> list[dict]:
    return [
        {"timestamp": ts, "event": "Commander", "Name": CMDR},
        {
            "timestamp": ts,
            "event": "LoadGame",
            "Commander": CMDR,
            "Ship": "Mandalay",
            "ShipID": 3,
            "ShipName": "",
            "ShipIdent": "TA-22M",
            "FuelLevel": 32.0,
            "FuelCapacity": 32.0,
            "Credits": 9603626,
        },
        {
            "timestamp": ts,
            "event": "Loadout",
            "Ship": "mandalay",
            "ShipID": 3,
            "ShipName": "",
            "ShipIdent": "TA-22M",
            "CargoCapacity": 8,
            "MaxJumpRange": 53.514061,
            "FuelCapacity": {"Main": 32.0, "Reserve": 0.5},
            "Modules": [{"Slot": "Armour", "Item": "mandalay_armour_grade1"}],
        },
        {
            "timestamp": ts,
            "event": "Location",
            "StarSystem": "Rajito",
            "SystemAddress": SYSTEM_ID,
            "StarPos": [125.9375, -109.96875, 21.28125],
            "Docked": True,
            "StationName": "Baird Plant",
            "MarketID": STATION_MARKET_ID,
        },
        {
            "timestamp": ts,
            "event": "Cargo",
            "Count": 0,
            "Inventory": [{"Name": "gold", "Count": 0}],
        },
        {"timestamp": ts, "event": "Music", "MusicTrack": "Exploration"},
        {"timestamp": ts, "event": "Fileheader", "part": 1},
    ]


def test_backfill_reconstructs_state_and_uses_cursors(client, env):
    journals = env / "journals"
    ts_old = iso_ago(hours=20)
    ts_new = iso_ago(hours=2)
    write_journal(journals / "Journal.2026-12-23T083043.01.log", loadout_events(ts_old))
    write_journal(journals / "Journal.2026-12-25T012612.01.log", loadout_events(ts_new))
    ensure_db()
    with connection() as conn:
        first = scan_journals(conn, journals)
        assert first["inserted"] > 0
        assert first["applied"] > 0
        cursors = {
            row["journal_file"]: row["byte_offset"]
            for row in conn.execute("SELECT journal_file, byte_offset FROM journal_cursors")
        }
        assert cursors["Journal.2026-12-23T083043.01.log"] == (
            journals / "Journal.2026-12-23T083043.01.log"
        ).stat().st_size
        assert cursors["Journal.2026-12-25T012612.01.log"] == (
            journals / "Journal.2026-12-25T012612.01.log"
        ).stat().st_size

        # Segunda pasada sin cambios: nada nuevo.
        second = scan_journals(conn, journals)
        assert second["events"] == 0
        assert second["inserted"] == 0

    state = client.get("/api/commander/state").json()
    assert state["commander"] == CMDR
    assert state["ship"]["type"] == "mandalay"
    assert state["ship"]["ident"] == "TA-22M"
    assert state["cargo"]["capacity"] == 8
    assert state["max_jump_range"] == 53.514061
    assert state["system"]["name"] == "Rajito"
    assert state["system"]["id64"] == SYSTEM_ID
    assert state["station"] == {"name": "Baird Plant", "market_id": STATION_MARKET_ID}
    assert state["docked"] is True
    assert state["credits"] == 9603626
    assert state["source"] == "journal"
    # Timestamp más reciente del journal nuevo (2 h): estado obsoleto => etiqueta.
    assert state["is_stale"] is True
    assert state["label"] == "Última sesión conocida"

    # Lo que no es relevante no se guarda, y lo enorme se descarta del payload.
    with connection() as conn:
        rows = conn.execute("SELECT event_type, payload_json FROM ingest_events").fetchall()
        types = {row["event_type"] for row in rows}
        assert "Music" not in types
        assert "Fileheader" not in types
        assert {"Commander", "LoadGame", "Loadout", "Location", "Cargo"} <= types
        for row in rows:
            assert "Modules" not in row["payload_json"]
            assert "Inventory" not in row["payload_json"]


def test_incremental_append_updates_state(client, env):
    journals = env / "journals"
    path = journals / "Journal.2026-12-25T012612.01.log"
    write_journal(path, loadout_events(iso_ago(hours=1)))
    ensure_db()
    with connection() as conn:
        scan_journals(conn, journals)
        first_offset = conn.execute(
            "SELECT byte_offset FROM journal_cursors WHERE journal_file = ?", (path.name,)
        ).fetchone()["byte_offset"]

        jump_ts = iso_ago(minutes=5)
        write_journal(
            path,
            [
                {
                    "timestamp": jump_ts,
                    "event": "FSDJump",
                    "StarSystem": "Destino",
                    "SystemAddress": 999,
                    "StarPos": [1.0, 2.0, 3.0],
                    "FuelLevel": 20.0,
                }
            ],
            append=True,
        )
        result = scan_journals(conn, journals)
        assert result["inserted"] == 1
        second_offset = conn.execute(
            "SELECT byte_offset FROM journal_cursors WHERE journal_file = ?", (path.name,)
        ).fetchone()["byte_offset"]
        assert second_offset > first_offset

    state = client.get("/api/commander/state").json()
    assert state["system"]["name"] == "Destino"
    assert state["station"] is None
    assert state["docked"] is False
    assert state["fuel"]["main"] == 20.0
    assert state["is_stale"] is False
    assert state["label"] == "En vivo"


def test_backfill_limits_number_of_files(env):
    journals = env / "journals"
    for index, day in enumerate(("2026-12-01", "2026-12-02", "2026-12-03"), start=1):
        events = loadout_events(iso_ago(days=10 - index))
        events[1]["Credits"] = 1000 * index  # type: ignore[index]
        write_journal(journals / f"Journal.{day}T100000.01.log", events)
    ensure_db()
    with connection() as conn:
        result = scan_journals(conn, journals, max_files=1)
        assert result["files"] == 1
        cursor_files = [
            row["journal_file"]
            for row in conn.execute("SELECT journal_file FROM journal_cursors")
        ]
        assert cursor_files == ["Journal.2026-12-03T100000.01.log"]
        credits = conn.execute(
            "SELECT credits FROM commander_state WHERE commander = ?", (CMDR,)
        ).fetchone()["credits"]
        assert credits == 3000


def test_market_event_in_journal_updates_markets(env):
    journals = env / "journals"
    ensure_db()
    ts = iso_ago(minutes=3)
    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO systems(id64, name, x, y, z, synced_at)"
            " VALUES (?, 'Rajito', 1, 2, 3, ?)",
            (SYSTEM_ID, ts),
        )
        conn.execute(
            "INSERT INTO stations(station_key, market_id, system_id64, name, synced_at)"
            " VALUES (?, ?, ?, 'Baird Plant', ?)",
            (f"spansh:{STATION_MARKET_ID}", STATION_MARKET_ID, SYSTEM_ID, ts),
        )
    write_journal(
        journals / "Journal.2026-12-25T012612.01.log",
        [
            {"timestamp": ts, "event": "Commander", "Name": CMDR},
            {
                "timestamp": ts,
                "event": "Market",
                "MarketID": STATION_MARKET_ID,
                "StationName": "Baird Plant",
                "StarSystem": "Rajito",
                "Items": [
                    {
                        "Name": "Gold",
                        "BuyPrice": 38000,
                        "SellPrice": 42000,
                        "Stock": 500,
                        "Demand": 2000,
                    }
                ],
            },
        ],
    )
    with connection() as conn:
        scan_journals(conn, journals)
    with connection() as conn:
        row = conn.execute(
            "SELECT buy_price, sell_price, source, quote_updated_at FROM markets"
            " WHERE market_id = ? AND commodity = 'gold'",
            (STATION_MARKET_ID,),
        ).fetchone()
        assert row is not None
        assert row["buy_price"] == 38000
        assert row["sell_price"] == 42000
        assert row["source"] == "edmc"
        assert row["quote_updated_at"] == ts
        station = conn.execute(
            "SELECT market_updated_at, market_updated_source, has_market_data"
            " FROM stations WHERE market_id = ?",
            (STATION_MARKET_ID,),
        ).fetchone()
        assert station["market_updated_source"] == "edmc"
        assert station["has_market_data"] == 1


def test_status_json_respects_timestamp_order(env):
    journals = env / "journals"
    reset_status_cache()
    ensure_db()
    old_ts = iso_ago(hours=3)
    with connection() as conn, conn:
        conn.execute(
            "INSERT INTO systems(id64, name, x, y, z, synced_at)"
            " VALUES (?, 'Rajito', 1, 2, 3, ?)",
            (SYSTEM_ID, old_ts),
        )
        conn.execute(
            "INSERT INTO stations(station_key, market_id, system_id64, name, synced_at)"
            " VALUES (?, ?, ?, 'Baird Plant', ?)",
            (f"spansh:{STATION_MARKET_ID}", STATION_MARKET_ID, SYSTEM_ID, old_ts),
        )
    write_journal(
        journals / "Journal.2026-12-25T012612.01.log",
        loadout_events(old_ts),
    )
    with connection() as conn:
        scan_journals(conn, journals)
        assert scan_status_file(conn, journals)["processed"] is False  # no existe Status.json

    status_ts = iso_ago(minutes=2)
    (journals / "Status.json").write_text(
        json.dumps(
            {"timestamp": status_ts, "event": "Status", "Flags": 1, "Fuel": 10.5, "Cargo": 2}
        ),
        encoding="utf-8",
    )
    with connection() as conn:
        result = scan_status_file(conn, journals, force=True)
        assert result["processed"] is True
        applied = result["applied"]
        assert applied is True
        row = conn.execute(
            "SELECT docked, fuel_main, cargo_count, event_timestamp, source"
            " FROM commander_state WHERE commander = ?",
            (CMDR,),
        ).fetchone()
        assert row["docked"] == 1
        assert row["fuel_main"] == 10.5
        assert row["cargo_count"] == 2
        assert row["event_timestamp"] == status_ts
        assert row["source"] == "journal"

    # Mismo archivo sin cambios: el monitor no lo reprocesa (caché por mtime/tamaño).
    with connection() as conn:
        assert scan_status_file(conn, journals)["processed"] is False

    # Status.json más viejo que el último evento: no pisa el estado.
    stale_ts = iso_ago(hours=5)
    (journals / "Status.json").write_text(
        json.dumps(
            {"timestamp": stale_ts, "event": "Status", "Flags": 0, "Fuel": 1.0, "Cargo": 7}
        ),
        encoding="utf-8",
    )
    with connection() as conn:
        result = scan_status_file(conn, journals, force=True)
        assert result["applied"] is False
        row = conn.execute(
            "SELECT docked, fuel_main, cargo_count, event_timestamp"
            " FROM commander_state WHERE commander = ?",
            (CMDR,),
        ).fetchone()
        assert row["docked"] == 1
        assert row["fuel_main"] == 10.5
        assert row["cargo_count"] == 2
        assert row["event_timestamp"] == status_ts
    reset_status_cache()


def test_partial_line_is_left_for_next_scan(env):
    journals = env / "journals"
    path = journals / "Journal.2026-12-25T012612.01.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    complete = json.dumps({"timestamp": iso_ago(minutes=10), "event": "Commander", "Name": CMDR})
    partial = (
        '{"timestamp":"2026-12-25T00:00:00Z","event":"LoadGame",'
        '"Commander":"TAJAPERRO","Credits":123,"Sh'
    )
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(complete + "\n" + partial)
    ensure_db()
    with connection() as conn:
        result = scan_journals(conn, journals)
        assert result["inserted"] == 1
        offset = conn.execute(
            "SELECT byte_offset FROM journal_cursors WHERE journal_file = ?", (path.name,)
        ).fetchone()["byte_offset"]
        assert offset == len(complete.encode("utf-8")) + 1
        # Al completarse la línea, la siguiente pasada la procesa.
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write('ip":"Mandalay"}\r\n')
        result = scan_journals(conn, journals)
        # El timestamp del evento parcial es antiguo pero se inserta igualmente.
        assert result["inserted"] >= 1
        state_row = conn.execute(
            "SELECT event_timestamp FROM commander_state WHERE commander = ?", (CMDR,)
        ).fetchone()
        assert state_row is not None
