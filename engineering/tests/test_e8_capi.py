from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_builds import _golden_loadout, _golden_modules

from app.scripts import sync_agent
from app.sources import capi, journals

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "journals"


def _capi_entry(module: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {"module": {"name": module["Item"]}}
    engineering = module.get("Engineering")
    if isinstance(engineering, dict):
        engineer: dict[str, Any] = {
            "engineerName": engineering.get("Engineer"),
            "engineerId": engineering.get("EngineerID"),
            "recipeName": engineering.get("BlueprintName"),
            "recipeLevel": engineering.get("Level"),
        }
        special = engineering.get("ExperimentalEffect")
        if special:
            engineer["specialModifications"] = [{"name": special}]
        entry["engineer"] = engineer
    return entry


def _capi_profile() -> dict[str, Any]:
    loadout = _golden_loadout()
    return {
        "timestamp": "2026-12-30T10:00:00Z",
        "commander": {"name": "CMDR Test", "currentShipId": 1},
        "ship": {
            "id": 1,
            "type": loadout["Ship"],
            "shipName": loadout["ShipName"],
            "shipID": loadout["ShipIdent"],
            "modules": {
                module["Slot"]: _capi_entry(module) for module in _golden_modules()
            },
        },
    }


def test_capi_profile_converts_golden_loadout() -> None:
    event = capi.profile_to_loadout_event({"data": _capi_profile()})

    assert event["event"] == "Loadout"
    assert event["Ship"] == "krait_mkii"
    assert event["ShipIdent"] == "TA-27K"
    assert event["ShipName"] == "Krait mk ii ingenieriz"
    assert event["timestamp"] == "2026-12-30T10:00:00Z"
    assert len(event["Modules"]) == 9
    first = event["Modules"][0]
    assert first["Slot"] == "LargeHardpoint1"
    assert first["Item"] == "hpt_multicannon_fixed_large"
    assert first["Engineering"] == {
        "BlueprintName": "Weapon_Overcharged",
        "Level": 5,
        "Engineer": 'Tod "The Blaster" McQuinn',
        "EngineerID": 300260,
        "ExperimentalEffect": "special_multicannon_autoloader",
    }

    parsed = journals.parse_import_payload({"loadout": event})
    assert parsed.loadout is not None
    assert parsed.loadout.ship_type == "krait_mkii"
    assert parsed.loadout.ship_ident == "TA-27K"
    assert [module.slot for module in parsed.loadout.modules] == [
        module["Slot"] for module in _golden_modules()
    ]


def test_capi_profile_lookup_errors_and_special_modifications() -> None:
    profile = _capi_profile()
    ship = profile.pop("ship")
    profile["commander"]["currentShipId"] = 2
    profile["ships"] = {"2": ship}
    event = capi.profile_to_loadout_event({"profile": profile})
    assert event["Ship"] == "krait_mkii"
    assert len(event["Modules"]) == 9

    booster = next(
        module for module in event["Modules"] if module["Slot"] == "TinyHardpoint1"
    )
    assert booster["Engineering"]["ExperimentalEffect"] == (
        "special_shieldbooster_supercapacitor"
    )

    with pytest.raises(capi.CapiProfileError):
        capi.profile_to_loadout_event({})
    with pytest.raises(capi.CapiProfileError):
        capi.profile_to_loadout_event(
            {"ship": {"name": "krait_mkii", "shipID": "X", "modules": {}}}
        )


def test_sync_agent_capi_profile_keeps_journal_materials_and_engineers(
    tmp_path: Path, client: TestClient
) -> None:
    profile = _capi_profile()
    profile["ship"]["shipID"] = "CAPI-1"
    profile["ship"]["modules"] = {
        key: profile["ship"]["modules"][key]
        for key in ("LargeHardpoint1", "LargeHardpoint2")
    }
    profile_path = tmp_path / "capi_profile.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")

    payload = sync_agent.build_synced_payload(str(FIXTURE_DIR), str(profile_path))

    assert "materials" in payload
    assert "engineer_progress" in payload
    assert payload["loadout"]["Ship"] == "krait_mkii"
    assert payload["loadout"]["ShipIdent"] == "CAPI-1"
    assert len(payload["loadout"]["Modules"]) == 2

    parsed = journals.parse_import_payload(payload)
    assert parsed.materials
    assert parsed.engineers
    assert parsed.loadout is not None
    assert parsed.loadout.ship_ident == "CAPI-1"
    assert len(parsed.loadout.modules) == 2

    response = client.post("/api/commander/import", json=payload)
    assert response.status_code == 201, response.text
    snapshot = response.json()["snapshot"]
    assert snapshot["source"] == "upload"
    assert snapshot["active_ship"]["ident"] == "CAPI-1"
    assert snapshot["materials_count"] > 0
    assert snapshot["engineers_count"] > 0


def test_sync_agent_cli_passes_capi_profile(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    captured: dict[str, Any] = {}

    def fake_sync_once(
        api_url: str,
        token: str,
        journal_dir: str,
        capi_profile_path: str | None = None,
    ) -> dict[str, Any]:
        captured.update(
            {
                "api_url": api_url,
                "token": token,
                "journal_dir": journal_dir,
                "capi_profile_path": capi_profile_path,
            }
        )
        return {
            "synced": True,
            "snapshot": {
                "id": 9,
                "materials_count": 45,
                "engineers_count": 10,
                "source": "api",
            },
        }

    monkeypatch.setattr(sync_agent, "sync_once", fake_sync_once)
    assert (
        sync_agent.main(
            [
                "--api-url",
                "https://cloud.example",
                "--token",
                "secret",
                "--journal-dir",
                "journals",
                "--capi-profile",
                "profile.json",
            ]
        )
        == 0
    )
    assert captured["capi_profile_path"] == "profile.json"
    output = json.loads(capsys.readouterr().out)
    assert output["synced"] is True
    assert output["snapshot_id"] == 9
