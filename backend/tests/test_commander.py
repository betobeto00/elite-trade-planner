"""Tests de Fase 2: estado del comandante, mercados desde EDMC y simulación."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.db import connection, ensure_db

CMDR = "TAJAPERRO"
SYSTEM_ID = 3382588642010
STATION_MARKET_ID = 3515448576


def iso_ago(**kwargs) -> str:
    moment = (datetime.now(UTC) - timedelta(**kwargs)).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


def post_events(client, token, *events, commander=CMDR):
    return client.post(
        "/api/ingest/edmc",
        json={"commander": commander, "events": list(events)},
        headers={"X-Bridge-Token": token},
    )


def journal_event(uid, event, ts, *, state=None, **fields):
    entry = {"event": event, "timestamp": ts, **fields}
    item = {
        "event_uid": uid,
        "kind": "journal",
        "event_type": event,
        "event_timestamp": ts,
        "entry": entry,
    }
    if state is not None:
        item["state"] = state
    return item


def seed_station(market_id=STATION_MARKET_ID):
    ensure_db()
    with connection() as conn, conn:
        conn.execute(
            "INSERT OR IGNORE INTO systems(id64, name, x, y, z, security, synced_at)"
            " VALUES (?, 'Rajito', 125.9375, -109.96875, 21.28125, 'High', ?)",
            (SYSTEM_ID, iso_ago(days=1)),
        )
        conn.execute(
            "INSERT OR IGNORE INTO stations(station_key, market_id, system_id64, name,"
            " controlling_minor_faction, synced_at)"
            " VALUES (?, ?, ?, 'Baird Plant', 'Union Cosmos', ?)",
            (f"spansh:{market_id}", market_id, SYSTEM_ID, iso_ago(days=1)),
        )


def test_state_404_without_events(client):
    resp = client.get("/api/commander/state")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"]


def test_ingest_journal_reconstructs_state(client, token):
    ts = iso_ago(minutes=2)
    resp = post_events(
        client,
        token,
        journal_event(
            "ev-loadgame",
            "LoadGame",
            ts,
            Commander=CMDR,
            Ship="Mandalay",
            ShipID=3,
            ShipName="",
            ShipIdent="TA-22M",
            FuelLevel=32.0,
            FuelCapacity=32.0,
            Credits=9603626,
        ),
        journal_event(
            "ev-loadout",
            "Loadout",
            ts,
            Ship="mandalay",
            ShipID=3,
            ShipName=" ",
            ShipIdent="TA-22M",
            CargoCapacity=8,
            MaxJumpRange=53.514061,
            FuelCapacity={"Main": 32.0, "Reserve": 0.5},
            Modules=[{"Slot": "Armour", "Item": "mandalay_armour_grade1"}],
        ),
        journal_event(
            "ev-location",
            "Location",
            ts,
            StarSystem="Rajito",
            SystemAddress=SYSTEM_ID,
            StarPos=[125.9375, -109.96875, 21.28125],
            Docked=True,
            StationName="Baird Plant",
            MarketID=STATION_MARKET_ID,
        ),
        journal_event(
            "ev-cargo",
            "Cargo",
            ts,
            Count=0,
            Inventory=[{"Name": "gold"}],
            state={
                "Ship": "Mandalay",
                "ShipID": 3,
                "Fuel": {"FuelMain": 32.0, "FuelReserve": 0.5},
                "Docked": True,
                "OnFoot": False,
            },
        ),
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["accepted"] == 4
    assert body["duplicates"] == 0

    state = client.get("/api/commander/state").json()
    assert state["commander"] == CMDR
    assert state["system"] == {
        "id64": SYSTEM_ID,
        "name": "Rajito",
        "x": 125.9375,
        "y": -109.96875,
        "z": 21.28125,
    }
    assert state["station"] == {"name": "Baird Plant", "market_id": STATION_MARKET_ID}
    assert state["docked"] is True
    assert state["on_foot"] is False
    assert state["ship"] == {"type": "mandalay", "id": 3, "name": "", "ident": "TA-22M"}
    assert state["max_jump_range"] == 53.514061
    assert state["fuel"] == {
        "main": 32.0,
        "reserve": 0.5,
        "capacity_main": 32.0,
        "capacity_reserve": 0.5,
    }
    assert state["cargo"] == {"capacity": 8, "count": 0}
    assert state["credits"] == 9603626
    assert state["source"] == "edmc"
    assert state["is_stale"] is False
    assert state["label"] == "En vivo"
    assert state["simulation_overrides"] is None
    assert token not in str(state)


def test_stale_state_has_label_and_age(client, token):
    ts = iso_ago(hours=2, minutes=5)
    resp = post_events(client, token, journal_event("ev-old", "Loadout", ts, Ship="mandalay"))
    assert resp.status_code == 202
    state = client.get("/api/commander/state").json()
    assert state["is_stale"] is True
    assert state["label"] == "Última sesión conocida"
    assert state["age_minutes"] >= 120


def test_duplicate_and_older_events_do_not_override(client, token):
    newer = iso_ago(minutes=5)
    older = iso_ago(minutes=30)
    first = journal_event(
        "ev-new", "LoadGame", newer, Commander=CMDR, Credits=1000, Ship="mandalay"
    )
    assert post_events(client, token, first).json()["accepted"] == 1
    dup = post_events(client, token, first).json()
    assert dup["accepted"] == 0
    assert dup["duplicates"] == 1

    stale_event = journal_event(
        "ev-stale", "LoadGame", older, Commander=CMDR, Credits=1, Ship="sidewinder"
    )
    assert post_events(client, token, stale_event).json()["accepted"] == 1
    state = client.get("/api/commander/state").json()
    assert state["credits"] == 1000
    assert state["ship"]["type"] == "mandalay"

    # Un evento sin campos de estado no pisa valores existentes.
    post_events(client, token, journal_event("ev-cargo", "Cargo", iso_ago(minutes=4), Count=3))
    state = client.get("/api/commander/state").json()
    assert state["cargo"]["count"] == 3
    assert state["credits"] == 1000


def test_fsdjump_clears_station_and_updates_position(client, token):
    ts = iso_ago(minutes=10)
    post_events(
        client,
        token,
        journal_event(
            "ev-dock",
            "Docked",
            ts,
            StarSystem="Rajito",
            SystemAddress=SYSTEM_ID,
            StarPos=[125.9375, -109.96875, 21.28125],
            StationName="Baird Plant",
            MarketID=STATION_MARKET_ID,
        ),
    )
    jump_ts = iso_ago(minutes=5)
    post_events(
        client,
        token,
        journal_event(
            "ev-fsd",
            "FSDJump",
            jump_ts,
            StarSystem="Destino",
            SystemAddress=999,
            StarPos=[10.0, 20.0, 30.0],
            FuelLevel=12.5,
        ),
    )
    state = client.get("/api/commander/state").json()
    assert state["system"]["name"] == "Destino"
    assert state["system"]["id64"] == 999
    assert state["station"] is None
    assert state["docked"] is False
    assert state["fuel"]["main"] == 12.5


def test_dashboard_and_cmdr_data_update_state(client, token):
    ts = iso_ago(minutes=3)
    post_events(client, token, journal_event("ev-load", "LoadGame", ts, Ship="mandalay"))
    dash_ts = iso_ago(minutes=2)
    resp = post_events(
        client,
        token,
        {
            "event_uid": "ev-dash",
            "kind": "dashboard",
            "event_timestamp": dash_ts,
            "entry": {"Flags": 1, "Fuel": 12.5, "Cargo": 4},
        },
    )
    assert resp.status_code == 202
    state = client.get("/api/commander/state").json()
    assert state["docked"] is True
    assert state["fuel"]["main"] == 12.5
    assert state["cargo"]["count"] == 4

    cmdr_ts = iso_ago(minutes=1)
    resp = post_events(
        client,
        token,
        {
            "event_uid": "ev-cmdr",
            "kind": "cmdr_data",
            "event_timestamp": cmdr_ts,
            "summary": {
                "commander": CMDR,
                "credits": 555,
                "ship": "Mandalay",
                "docked": False,
                "system": {"name": "Rajito", "id64": SYSTEM_ID},
                "station": {"name": "Baird Plant", "market_id": STATION_MARKET_ID},
                "unexpected": "ignorado",
            },
        },
    )
    assert resp.status_code == 202
    state = client.get("/api/commander/state").json()
    assert state["credits"] == 555
    assert state["ship"]["type"] == "mandalay"
    assert state["docked"] is False
    assert state["system"]["id64"] == SYSTEM_ID
    assert "unexpected" not in str(state)


def test_market_event_upserts_only_if_newer(client, token):
    seed_station()
    ts = iso_ago(minutes=5)
    market_event = journal_event(
        "ev-market",
        "Market",
        ts,
        MarketID=STATION_MARKET_ID,
        StationName="Baird Plant",
        StarSystem="Rajito",
        Items=[
            {
                "Name": "Gold",
                "BuyPrice": 38000,
                "SellPrice": 42000,
                "Stock": 500,
                "Demand": 2000,
                "Category": "Metals",
            },
            {"Name": "gold", "BuyPrice": 39000, "SellPrice": 42500, "Stock": 10, "Demand": 20},
            {"Bad": True},
        ],
    )
    resp = post_events(client, token, market_event)
    assert resp.status_code == 202
    assert resp.json()["accepted"] == 1

    with connection() as conn:
        rows = conn.execute(
            "SELECT commodity, buy_price, sell_price, supply, demand, category,"
            " quote_updated_at, source FROM markets WHERE market_id = ?",
            (STATION_MARKET_ID,),
        ).fetchall()
        assert len(rows) == 1
        row = rows[0]
        assert row["commodity"] == "gold"
        assert row["buy_price"] == 39000
        assert row["sell_price"] == 42500
        assert row["supply"] == 10
        assert row["demand"] == 20
        assert row["category"] == "Metals"
        assert row["quote_updated_at"] == ts
        assert row["source"] == "edmc"

        commodity = conn.execute(
            "SELECT display_name, category FROM commodities WHERE commodity_key = 'gold'"
        ).fetchone()
        assert commodity["display_name"] == "Gold"
        assert commodity["category"] == "Metals"

        station = conn.execute(
            "SELECT market_updated_at, market_updated_source, has_market_data"
            " FROM stations WHERE market_id = ?",
            (STATION_MARKET_ID,),
        ).fetchone()
        assert station["market_updated_at"] == ts
        assert station["market_updated_source"] == "edmc"
        assert station["has_market_data"] == 1

    # Evento más antiguo con precios distintos: no pisa.
    older = iso_ago(minutes=30)
    old_event = journal_event(
        "ev-market-old",
        "Market",
        older,
        MarketID=STATION_MARKET_ID,
        Items=[{"Name": "Gold", "BuyPrice": 1, "SellPrice": 2, "Stock": 1, "Demand": 1}],
    )
    assert post_events(client, token, old_event).json()["accepted"] == 1
    with connection() as conn:
        row = conn.execute(
            "SELECT buy_price, source, quote_updated_at FROM markets"
            " WHERE market_id = ? AND commodity = 'gold'",
            (STATION_MARKET_ID,),
        ).fetchone()
        assert row["buy_price"] == 39000
        assert row["quote_updated_at"] == ts

    # Evento más reciente: actualiza.
    newer = iso_ago(minutes=1)
    new_event = journal_event(
        "ev-market-new",
        "Market",
        newer,
        MarketID=STATION_MARKET_ID,
        Items=[{"Name": "gold", "BuyPrice": 40000, "SellPrice": 44000, "Stock": 7, "Demand": 9}],
    )
    assert post_events(client, token, new_event).json()["accepted"] == 1
    with connection() as conn:
        row = conn.execute(
            "SELECT buy_price, sell_price, quote_updated_at FROM markets"
            " WHERE market_id = ? AND commodity = 'gold'",
            (STATION_MARKET_ID,),
        ).fetchone()
        assert row["buy_price"] == 40000
        assert row["sell_price"] == 44000
        assert row["quote_updated_at"] == newer


def test_cmdr_data_market_summary_updates_markets(client, token):
    seed_station()
    ts = iso_ago(minutes=2)
    resp = post_events(
        client,
        token,
        {
            "event_uid": "ev-cmdr-market",
            "kind": "cmdr_data",
            "event_timestamp": ts,
            "summary": {
                "commander": CMDR,
                "credits": 10,
                "market": {
                    "market_id": STATION_MARKET_ID,
                    "timestamp": ts,
                    "commodities": [
                        {
                            "name": "gold",
                            "buy_price": 41000,
                            "sell_price": 45000,
                            "supply": 30,
                            "demand": 40,
                        }
                    ],
                },
            },
        },
    )
    assert resp.status_code == 202
    with connection() as conn:
        row = conn.execute(
            "SELECT buy_price, sell_price, supply, demand, source FROM markets"
            " WHERE market_id = ? AND commodity = 'gold'",
            (STATION_MARKET_ID,),
        ).fetchone()
        assert row["buy_price"] == 41000
        assert row["sell_price"] == 45000
        assert row["supply"] == 30
        assert row["demand"] == 40
        assert row["source"] == "edmc"


def test_simulation_overrides_put_and_delete(client, token):
    assert client.put("/api/commander/state/simulation", json={"credits": 1}).status_code == 404

    ts = iso_ago(minutes=1)
    post_events(
        client,
        token,
        journal_event("ev-load", "LoadGame", ts, Commander=CMDR, Credits=100, Ship="mandalay"),
    )
    bad_cases = [
        {"unknown": 1},
        {"credits": -1},
        {"cargo_capacity": 0},
        {"max_jump_range": "x"},
        [],
    ]
    for packet in bad_cases:
        resp = client.put("/api/commander/state/simulation", json=packet)
        assert resp.status_code == 400, packet
        assert resp.json()["error"]["code"] == "INVALID_REQUEST"

    resp = client.put(
        "/api/commander/state/simulation",
        json={"credits": 500000, "cargo_capacity": 64, "max_jump_range": 40.5},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["credits"] == 100
    assert body["simulation_overrides"] == {
        "credits": 500000,
        "cargo_capacity": 64,
        "max_jump_range": 40.5,
    }
    assert client.get("/api/commander/state").json()["simulation_overrides"] == (
        body["simulation_overrides"]
    )

    cleared = client.delete("/api/commander/state/simulation")
    assert cleared.status_code == 200
    assert cleared.json()["simulation_overrides"] is None


def test_bridge_settings_counts_outbox_pending(client, env, token):
    from app.api.settings import _outbox_cache

    _outbox_cache.clear()
    outbox = env / "plugin_outbox.jsonl"
    outbox.write_text(
        '{"commander":"A","event":{}}\n\n{"commander":"B","event":{}}\n',
        encoding="utf-8",
    )
    body = client.get("/api/settings").json()
    assert body["bridge"]["outbox_pending"] == 2
    assert token not in str(body)
