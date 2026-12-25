"""Tests del plugin EDMC (bridge.py/load.py) sin EDMC ni red real."""

from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "edmc_plugin" / "EliteTradeBridge"


def load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, PLUGIN_DIR / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def bridge():
    return load_module("etp_test_bridge", "bridge.py")


def make_bridge(bridge, tmp_path, sender, **kwargs):
    (tmp_path / "bridge.json").write_text(
        json.dumps({"url": "http://127.0.0.1:8787", "token": "a" * 64}), encoding="utf-8"
    )
    return bridge.Bridge(data_dir=tmp_path, sender=sender, backoff_seconds=(0.01,), **kwargs)


def test_journal_event_sanitizes_and_is_deterministic(bridge):
    entry = {
        "timestamp": "2026-12-23T12:30:00Z",
        "event": "FSDJump",
        "StarSystem": "Rajito",
        "SystemAddress": 3382588642010,
        "StarPos": [125.9375, -109.96875, 21.28125],
        "FuelLevel": 30.5,
        "Token": "no-debe-salir",
        "Modules": [{"Slot": "Armour", "Item": "x"}],
    }
    state = {
        "Ship": "Mandalay",
        "ShipID": 3,
        "Fuel": {"FuelMain": 30.5, "FuelReserve": 0.5},
        "Cargo": 0,
        "Credits": 9624271,
        "Docked": False,
        "OnFoot": False,
        "AccessToken": "secreto",
    }
    event = bridge.build_journal_event("TAJAPERRO", "Rajito", None, entry, state)
    assert event is not None
    assert event["kind"] == "journal"
    assert event["event_type"] == "FSDJump"
    assert event["event_timestamp"] == "2026-12-23T12:30:00Z"
    assert event["event_uid"].startswith("edmc-")
    assert event["entry"]["StarSystem"] == "Rajito"
    assert event["entry"]["StarPos"] == [125.9375, -109.96875, 21.28125]
    assert "Token" not in event["entry"]
    assert "Modules" not in event["entry"]
    assert event["state"]["Fuel"] == {"FuelMain": 30.5, "FuelReserve": 0.5}
    assert "AccessToken" not in event["state"]
    serialized = json.dumps(event)
    assert "no-debe-salir" not in serialized
    assert "secreto" not in serialized

    again = bridge.build_journal_event("TAJAPERRO", "Rajito", None, entry, state)
    assert again["event_uid"] == event["event_uid"]
    other = bridge.build_journal_event("OTRO", "Rajito", None, entry, state)
    assert other["event_uid"] != event["event_uid"]


def test_journal_ignores_unrelated_and_huge_fields(bridge):
    assert bridge.build_journal_event(
        "CMDR", "Rajito", None, {"event": "Music", "MusicTrack": "Exploration"}, None
    ) is None
    loadout = {
        "timestamp": "2026-12-23T12:32:37Z",
        "event": "Loadout",
        "Ship": "mandalay",
        "ShipID": 3,
        "CargoCapacity": 8,
        "MaxJumpRange": 53.514061,
        "FuelCapacity": {"Main": 32.0, "Reserve": 0.5},
        "Modules": [{"Slot": f"S{index}", "Item": "x"} for index in range(200)],
    }
    event = bridge.build_journal_event("TAJAPERRO", "Rajito", "Baird Plant", loadout, {})
    assert event is not None
    assert "Modules" not in event["entry"]
    assert event["entry"]["FuelCapacity"] == {"Main": 32.0, "Reserve": 0.5}
    cargo = {
        "timestamp": "2026-12-23T12:32:37Z",
        "event": "Cargo",
        "Count": 2,
        "Inventory": [{"Name": "gold", "Count": 2}],
    }
    cargo_event = bridge.build_journal_event("TAJAPERRO", "Rajito", None, cargo, None)
    assert "Inventory" not in cargo_event["entry"]
    assert cargo_event["entry"]["Count"] == 2


def test_dashboard_dedupes_identical_payloads(bridge, tmp_path):
    instance = make_bridge(bridge, tmp_path, lambda url, token, body: 202)
    first = bridge.build_dashboard_event(
        "TAJAPERRO", {"Flags": 1, "Fuel": 12.5, "Cargo": 4, "timestamp": "2026-12-25T00:00:00Z"}
    )
    same = bridge.build_dashboard_event(
        "TAJAPERRO", {"Flags": 1, "Fuel": 12.5, "Cargo": 4, "timestamp": "2026-12-25T00:00:01Z"}
    )
    changed = bridge.build_dashboard_event(
        "TAJAPERRO", {"Flags": 0, "Fuel": 11.0, "Cargo": 4, "timestamp": "2026-12-25T00:00:02Z"}
    )
    assert instance.enqueue(first, commander="TAJAPERRO") is True
    assert instance.enqueue(same, commander="TAJAPERRO") is False
    assert instance.enqueue(changed, commander="TAJAPERRO") is True
    assert instance.pending_count() == 2


def test_cmdr_data_summary_is_sanitized(bridge):
    class FakeCapidata(dict):
        pass

    data = FakeCapidata(
        {
            "commander": {"name": "TAJAPERRO"},
            "credits": 9624271,
            "ship": {"name": "Mandalay", "ident": "TA-22M"},
            "docked": True,
            "lastSystem": {"name": "Rajito", "id64": 3382588642010},
            "lastStarport": {"name": "Baird Plant", "id": 3515448576},
            "access_token": "SECRETO",
            "refresh_token": "SECRETO2",
            "market": {
                "market_id": 3515448576,
                "timestamp": "2026-12-23T22:46:40Z",
                "commodities": [
                    {
                        "name": "gold",
                        "buyPrice": 38000,
                        "sellPrice": 42000,
                        "stock": 500,
                        "demand": 2000,
                        "secret": "x",
                    }
                ],
            },
        }
    )
    event = bridge.build_cmdr_data_event(data)
    assert event is not None
    assert event["kind"] == "cmdr_data"
    summary = event["summary"]
    assert summary["commander"] == "TAJAPERRO"
    assert summary["credits"] == 9624271
    assert summary["ship"] == "mandalay"
    assert summary["docked"] is True
    assert summary["system"] == {"name": "Rajito", "id64": 3382588642010}
    assert summary["station"] == {"name": "Baird Plant", "market_id": 3515448576}
    assert summary["market"]["market_id"] == 3515448576
    assert summary["market"]["commodities"] == [
        {"name": "gold", "buy_price": 38000, "sell_price": 42000, "supply": 500, "demand": 2000}
    ]
    serialized = json.dumps(event)
    assert "SECRETO" not in serialized
    assert "secret" not in serialized
    assert "refresh_token" not in serialized
    assert "access_token" not in serialized


def test_endpoint_url_validation(bridge):
    assert bridge.endpoint_url("http://127.0.0.1:8787") == "http://127.0.0.1:8787/api/ingest/edmc"
    assert bridge.endpoint_url("http://localhost:8787/") == "http://localhost:8787/api/ingest/edmc"
    assert bridge.endpoint_url("http://[::1]:8787") == "http://[::1]:8787/api/ingest/edmc"
    assert bridge.endpoint_url("https://ejemplo.test") == "https://ejemplo.test/api/ingest/edmc"
    for bad in (
        "http://example.com",
        "ftp://127.0.0.1",
        "http://user:pass@127.0.0.1:8787",
        "notaurl",
    ):
        with pytest.raises(ValueError):
            bridge.endpoint_url(bad)


def test_redaction_hides_tokens(bridge):
    token = "a" * 64
    text = bridge.redact_text(
        f"X-Bridge-Token: {token} Authorization: Bearer abc.def ghp_{'x' * 30} {token}"
    )
    assert token not in text
    assert "abc.def" not in text
    assert "ghp_" not in text


def test_outbox_persists_and_replays_after_restart(bridge, tmp_path):
    def failing(url, token, body):
        raise OSError("backend apagado")

    instance = make_bridge(bridge, tmp_path, failing)
    journal = bridge.build_journal_event(
        "TAJAPERRO",
        "Rajito",
        None,
        {"timestamp": "2026-12-23T12:30:00Z", "event": "FSDJump", "StarSystem": "Rajito"},
        None,
    )
    cmdr = bridge.build_cmdr_data_event({"commander": "TAJAPERRO", "credits": 10})
    assert instance.enqueue(journal, commander="TAJAPERRO") is True
    assert instance.enqueue(cmdr) is True
    assert instance.send_pending_once() == "retry"
    assert instance.pending_count() == 2

    outbox = tmp_path / "plugin_outbox.jsonl"
    lines = [line for line in outbox.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 2
    assert "a" * 64 not in outbox.read_text(encoding="utf-8")

    sent: list[tuple[str, str, dict]] = []

    def ok(url, token, body):
        sent.append((url, token, json.loads(body.decode("utf-8"))))
        return 202

    restarted = make_bridge(bridge, tmp_path, ok)
    assert restarted.pending_count() == 2
    assert restarted.send_pending_once() == "ok"
    assert restarted.pending_count() == 1
    assert restarted.send_pending_once() == "ok"
    assert restarted.pending_count() == 0
    assert restarted.send_pending_once() == "empty"

    assert len(sent) == 2
    assert sent[0][0] == "http://127.0.0.1:8787/api/ingest/edmc"
    assert sent[0][1] == "a" * 64
    assert sent[0][2]["plugin_version"] == bridge.PLUGIN_VERSION
    assert sent[0][2]["commander"] == "TAJAPERRO"
    assert len(sent[0][2]["events"]) == 1
    assert sent[0][2]["events"][0]["event_uid"] == journal["event_uid"]
    assert sent[1][2]["events"][0]["kind"] == "cmdr_data"
    assert restarted.send_pending_once() == "empty"
    assert outbox.read_text(encoding="utf-8").strip() == ""


def test_batch_groups_by_commander_and_limits(bridge, tmp_path):
    sent: list[dict] = []

    def ok(url, token, body):
        sent.append(json.loads(body.decode("utf-8")))
        return 202

    instance = make_bridge(bridge, tmp_path, ok, max_batch_events=2)
    for index in range(3):
        event = bridge.build_cmdr_data_event({"commander": "A", "credits": index})
        instance.enqueue(event, commander="A")
    instance.enqueue(
        bridge.build_cmdr_data_event({"commander": "B", "credits": 1}), commander="B"
    )
    assert instance.send_pending_once() == "ok"
    assert sent[0]["commander"] == "A"
    assert len(sent[0]["events"]) == 2
    assert instance.pending_count() == 2
    assert instance.send_pending_once() == "ok"
    assert sent[1]["commander"] == "A"
    assert len(sent[1]["events"]) == 1
    assert instance.send_pending_once() == "ok"
    assert sent[2]["commander"] == "B"


def test_http_error_handling(bridge, tmp_path):
    status_holder = {"code": 401}

    def sender(url, token, body):
        return status_holder["code"]

    instance = make_bridge(bridge, tmp_path, sender)
    event = bridge.build_cmdr_data_event({"commander": "TAJAPERRO", "credits": 1})
    instance.enqueue(event)
    assert instance.send_pending_once() == "retry"
    assert instance.pending_count() == 1
    status_holder["code"] = 202
    assert instance.send_pending_once() == "ok"
    assert instance.pending_count() == 0

    broken = bridge.build_cmdr_data_event({"commander": "TAJAPERRO", "credits": 2})
    instance.enqueue(broken)
    status_holder["code"] = 400
    assert instance.send_pending_once() == "drop"
    assert instance.pending_count() == 0


def test_missing_bridge_json_keeps_events(bridge, tmp_path):
    instance = bridge.Bridge(
        data_dir=tmp_path, sender=lambda url, token, body: 202, backoff_seconds=(0.01,)
    )
    event = bridge.build_cmdr_data_event({"commander": "TAJAPERRO", "credits": 1})
    assert instance.enqueue(event) is True
    assert instance.send_pending_once() == "retry"
    assert instance.pending_count() == 1
    outbox = tmp_path / "plugin_outbox.jsonl"
    assert len(outbox.read_text(encoding="utf-8").splitlines()) == 1


def test_worker_sends_in_background_and_plugin_log_has_no_token(bridge, tmp_path):
    bridge.setup_plugin_logging(tmp_path)
    sent: list[bytes] = []

    def ok(url, token, body):
        sent.append(body)
        return 202

    instance = make_bridge(bridge, tmp_path, ok, batch_wait=0.05)
    instance.start()
    try:
        event = bridge.build_cmdr_data_event({"commander": "TAJAPERRO", "credits": 7})
        assert instance.enqueue(event, commander="TAJAPERRO")
        deadline = time.monotonic() + 3.0
        while instance.pending_count() > 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert instance.pending_count() == 0
        assert len(sent) == 1
    finally:
        instance.stop(timeout=2.0)
    log_text = (tmp_path / "logs" / "plugin.log").read_text(encoding="utf-8")
    assert "a" * 64 not in log_text
    assert "Lote enviado" in log_text


def test_load_hooks_are_inert_without_start():
    load = load_module("etp_test_load", "load.py")
    assert load.PLUGIN_NAME == "EliteTradeBridge"
    assert load.journal_entry("CMDR", False, "Rajito", None, {"event": "FSDJump"}, None) is None
    assert load.dashboard_entry("CMDR", False, {"Flags": 0}) is None
    assert load.cmdr_data({"commander": "CMDR"}, False) is None
    load.plugin_stop()
