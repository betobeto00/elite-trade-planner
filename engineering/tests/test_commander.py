from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_plan import GOLDEN_ENGINEERS, GOLDEN_MATERIALS, import_golden_build

from app.sources import journals


def _write_journal(directory: Path, name: str, events: list[dict[str, Any]]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(
        "\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n",
        encoding="utf-8",
    )
    return path


def _materials_event(timestamp: str, items: list[tuple[str, str, int]]) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event": "Materials",
        "timestamp": timestamp,
        "Raw": [],
        "Manufactured": [],
        "Encoded": [],
    }
    section = {"raw": "Raw", "manufactured": "Manufactured", "encoded": "Encoded"}
    for key, category, count in items:
        event[section[category]].append({"Name": key, "Count": count})
    return event


def _golden_engineer_progress() -> dict[str, Any]:
    engineers = []
    for ed_id, _engineer_id, name, status, rank, progress in GOLDEN_ENGINEERS:
        engineers.append(
            {
                "Engineer": name,
                "EngineerID": ed_id,
                "Progress": status.capitalize(),
                "Rank": rank,
                "RankProgress": progress,
            }
        )
    return {
        "event": "EngineerProgress",
        "timestamp": "2026-12-29T18:58:23Z",
        "Engineers": engineers,
    }


def test_journals_reader_accumulates_latest_state_and_tolerates_unknowns(
    tmp_path: Path,
) -> None:
    journal_dir = tmp_path / "journals"
    _write_journal(
        journal_dir,
        "Journal.2026-12-29T18.58.00.01.log",
        [
            _materials_event(
                "2026-12-29T18:58:00Z",
                [("nickel", "raw", 1), ("focuscrystals", "manufactured", 2)],
            ),
            {
                "event": "EngineerProgress",
                "timestamp": "2026-12-29T18:50:00Z",
                "Engineers": [
                    {
                        "Engineer": "Felicity Farseer",
                        "EngineerID": 300100,
                        "Progress": "Unlocked",
                        "Rank": 2,
                        "RankProgress": 5,
                    },
                    {
                        "Engineer": 'Tod "The Blaster" McQuinn',
                        "EngineerID": 300260,
                        "Progress": "Known",
                        "Rank": 2,
                        "RankProgress": 5,
                    },
                    {
                        "Engineer": "Elvira Martuuk",
                        "EngineerID": 300160,
                        "Progress": "Acquainted",
                        "Rank": 1,
                        "RankProgress": 20,
                    },
                    {
                        "Engineer": "The Dweller",
                        "EngineerID": 300180,
                        "Progress": "Barred",
                        "Rank": 0,
                        "RankProgress": 0,
                    },
                    {
                        "Engineer": "Hero Ferrari",
                        "EngineerID": 400003,
                        "Progress": "Unlocked",
                        "Rank": 5,
                        "RankProgress": 50,
                    },
                ],
            },
            {
                "event": "Loadout",
                "timestamp": "2026-12-29T20:00:00Z",
                "Ship": "sidewinder",
                "ShipIdent": "OLD-1",
                "ShipName": "Old",
                "Modules": [],
            },
        ],
    )
    _write_journal(
        journal_dir,
        "Journal.2026-12-29T19.00.00.01.log",
        [
            _materials_event(
                "2026-12-29T18:58:21Z",
                [
                    ("nickel", "raw", 6),
                    ("focuscrystals", "manufactured", 21),
                    ("scandatabanks", "encoded", 12),
                    ("newmaterial", "encoded", 3),
                ],
            ),
            {
                "event": "EngineerProgress",
                "timestamp": "2026-12-29T18:58:23Z",
                "Engineers": [
                    {
                        "Engineer": "Felicity Farseer",
                        "EngineerID": 300100,
                        "Progress": "Unlocked",
                        "Rank": 3,
                        "RankProgress": 12,
                    }
                ],
            },
            {
                "event": "EngineerProgress",
                "timestamp": "2026-12-29T19:00:00Z",
                "Engineer": 'Tod "The Blaster" McQuinn',
                "EngineerID": 300260,
                "Rank": 4,
                "RankProgress": 10,
            },
            {
                "event": "EngineerProgress",
                "timestamp": "2026-12-29T19:00:01Z",
                "Engineer": "The Sarge",
                "EngineerID": 300040,
                "Rank": 2,
                "RankProgress": 5,
            },
            {
                "event": "Loadout",
                "timestamp": "2026-12-29T20:54:55Z",
                "Ship": "krait_mkii",
                "ShipIdent": "TA-27K",
                "ShipName": "Krait mk ii ingenieriz",
                "Modules": [
                    {
                        "Slot": "LargeHardpoint1",
                        "Item": "hpt_multicannon_fixed_large",
                        "Engineering": {
                            "BlueprintName": "Weapon_Overcharged",
                            "Level": 5,
                        },
                    }
                ],
            },
            {"event": "UnknownEvent", "timestamp": "2026-12-29T21:00:00Z"},
        ],
    )

    data = journals.read_journals(str(journal_dir))

    assert data.journal_dir == str(journal_dir)
    assert data.materials is not None
    assert set(data.materials) == {
        "nickel",
        "focuscrystals",
        "scandatabanks",
        "newmaterial",
    }
    assert data.materials["nickel"].count == 6
    assert data.materials["newmaterial"].category == "encoded"
    assert data.materials_at == "2026-12-29T18:58:21Z"

    states = data.engineers
    assert states[300100].status == "unlocked"
    assert states[300100].rank == 3
    assert states[300100].rank_progress == 12.0
    assert states[300100].raw_progress == "Unlocked"
    assert states[300260].status == "known"
    assert states[300260].rank == 4
    assert states[300260].rank_progress == 10.0
    assert states[300160].status == "acquainted"
    assert states[300180].status == "barred"
    assert states[400003].status == "unlocked"
    assert states[400003].rank == 5
    assert states[300040].status == "unlocked"
    assert states[300040].rank == 2
    assert states[300040].raw_progress is None
    assert data.engineers_at == "2026-12-29T19:00:01Z"

    assert data.loadout is not None
    assert data.loadout.ship_type == "krait_mkii"
    assert data.loadout.ship_ident == "TA-27K"
    assert data.loadout.ship_name == "Krait mk ii ingenieriz"
    assert data.loadout.modules[0].slot == "LargeHardpoint1"
    assert data.loadout.modules[0].item_symbol == "hpt_multicannon_fixed_large"
    assert data.loadout.modules[0].engineering_json is not None
    assert data.loadout_at == "2026-12-29T20:54:55Z"

    with pytest.raises(journals.JournalsError) as exc_info:
        journals.read_journals(str(tmp_path / "missing"))
    assert exc_info.value.code == "JOURNAL_DIR_NOT_FOUND"

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(journals.JournalsError) as exc_info:
        journals.read_journals(str(empty_dir))
    assert exc_info.value.code == "NO_JOURNAL_DATA"

    with pytest.raises(journals.JournalsError) as exc_info:
        journals.read_journals(str(journal_dir / "Journal.2026-12-29T18.58.00.01.log"))
    assert exc_info.value.code == "JOURNAL_DIR_NOT_FOUND"

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(journals.os, "access", lambda *args, **kwargs: False)
    try:
        with pytest.raises(journals.JournalsError) as exc_info:
            journals.read_journals(str(journal_dir))
        assert exc_info.value.code == "JOURNAL_DIR_NOT_READABLE"
    finally:
        monkeypatch.undo()


def test_commander_refresh_endpoint_materials_and_settings(
    client: TestClient, tmp_path: Path
) -> None:
    assert client.get("/api/commander/state").json() == {"snapshot": None}
    missing = client.get("/api/commander/materials")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NO_SNAPSHOT"

    journal_dir = tmp_path / "journals"
    _write_journal(
        journal_dir,
        "Journal.2026-12-29T18.58.21.01.log",
        [
            _materials_event(
                "2026-12-29T18:58:21Z",
                [
                    ("scandatabanks", "encoded", 12),
                    ("nickel", "raw", 6),
                    ("focuscrystals", "manufactured", 21),
                    ("mysterymaterial", "manufactured", 4),
                ],
            ),
            {
                "event": "EngineerProgress",
                "timestamp": "2026-12-29T18:58:23Z",
                "Engineers": [
                    {
                        "Engineer": 'Tod "The Blaster" McQuinn',
                        "EngineerID": 300260,
                        "Progress": "Unlocked",
                        "Rank": 3,
                        "RankProgress": 2,
                    },
                    {
                        "Engineer": "Hero Ferrari",
                        "EngineerID": 400003,
                        "Progress": "Unlocked",
                        "Rank": 5,
                        "RankProgress": 50,
                    },
                ],
            },
            {
                "event": "Loadout",
                "timestamp": "2026-12-29T20:54:55Z",
                "Ship": "krait_mkii",
                "ShipIdent": "TA-27K",
                "ShipName": "Krait mk ii ingenieriz",
                "Modules": [
                    {
                        "Slot": "LargeHardpoint1",
                        "Item": "hpt_multicannon_fixed_large",
                        "Engineering": {
                            "BlueprintName": "Weapon_Overcharged",
                            "Level": 5,
                        },
                    }
                ],
            },
        ],
    )

    response = client.post(
        "/api/commander/refresh", json={"journal_dir": str(journal_dir)}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["refreshed"] is True
    snapshot = body["snapshot"]
    assert snapshot["id"] == 1
    assert snapshot["source"] == "journals"
    assert snapshot["journal_dir"] == str(journal_dir)
    assert snapshot["materials_at"] == "2026-12-29T18:58:21Z"
    assert snapshot["engineers_at"] == "2026-12-29T18:58:23Z"
    assert snapshot["loadout_at"] == "2026-12-29T20:54:55Z"
    assert snapshot["active_ship"] == {
        "ship_type": "krait_mkii",
        "ident": "TA-27K",
        "name": "Krait mk ii ingenieriz",
    }
    assert snapshot["materials_count"] == 4
    assert snapshot["engineers_count"] == 2
    assert snapshot["engineers"] == [
        {
            "engineer_id": "tod-mcquinn",
            "ed_id": 300260,
            "name": 'Tod "The Blaster" McQuinn',
            "status": "unlocked",
            "rank": 3,
            "rank_progress": 2.0,
            "raw_progress": "Unlocked",
            "in_catalog": True,
        },
        {
            "engineer_id": "hero-ferrari",
            "ed_id": 400003,
            "name": "Hero Ferrari",
            "status": "unlocked",
            "rank": 5,
            "rank_progress": 50.0,
            "raw_progress": "Unlocked",
            "in_catalog": True,
        },
    ]

    state = client.get("/api/commander/state").json()
    assert state == {"snapshot": snapshot}

    materials_response = client.get("/api/commander/materials")
    assert materials_response.status_code == 200
    materials = materials_response.json()
    assert materials["snapshot_id"] == 1
    assert [item["key"] for item in materials["materials"]] == [
        "nickel",
        "mysterymaterial",
        "focuscrystals",
        "scandatabanks",
    ]
    assert materials["materials"][0] == {
        "key": "nickel",
        "display_name": "Nickel",
        "display_name_en": "Nickel",
        "kind": "raw",
        "group": "Category5",
        "count": 6,
        "in_catalog": True,
    }
    unknown = materials["materials"][1]
    assert unknown == {
        "key": "mysterymaterial",
        "display_name": "mysterymaterial",
        "display_name_en": "mysterymaterial",
        "kind": "manufactured",
        "group": None,
        "count": 4,
        "in_catalog": False,
    }

    assert client.get("/api/settings").json()["journal_dir"] != str(journal_dir)
    updated = client.put(
        "/api/settings",
        json={"journal_dir": str(journal_dir), "include_colonia_default": True},
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "journal_dir": str(journal_dir),
        "include_colonia_default": True,
        "port": 8788,
    }
    assert client.get("/api/settings").json()["journal_dir"] == str(journal_dir)

    # Sin override usa journal_dir persistido en settings.
    second = client.post("/api/commander/refresh", json={})
    assert second.status_code == 201, second.text
    assert second.json()["snapshot"]["id"] == 2
    assert second.json()["snapshot"]["journal_dir"] == str(journal_dir)

    other_dir = tmp_path / "other_journals"
    _write_journal(
        other_dir,
        "Journal.2026-12-29T19.00.00.01.log",
        [
            _materials_event(
                "2026-12-29T19:00:00Z",
                [("nickel", "raw", 99)],
            )
        ],
    )
    third = client.post(
        "/api/commander/refresh", json={"journal_dir": str(other_dir)}
    )
    assert third.status_code == 201, third.text
    assert third.json()["snapshot"]["journal_dir"] == str(other_dir)
    assert third.json()["snapshot"]["materials_count"] == 1
    assert client.get("/api/settings").json()["journal_dir"] == str(journal_dir)

    missing_dir = client.post(
        "/api/commander/refresh", json={"journal_dir": str(tmp_path / "nope")}
    )
    assert missing_dir.status_code == 400
    assert missing_dir.json()["error"]["code"] == "JOURNAL_DIR_NOT_FOUND"

    empty_override = client.post(
        "/api/commander/refresh", json={"journal_dir": "   "}
    )
    assert empty_override.status_code == 400
    assert empty_override.json()["error"]["code"] == "JOURNAL_DIR_NOT_FOUND"

    no_data_dir = tmp_path / "no_data"
    no_data_dir.mkdir()
    no_data = client.post(
        "/api/commander/refresh", json={"journal_dir": str(no_data_dir)}
    )
    assert no_data.status_code == 422
    assert no_data.json()["error"]["code"] == "NO_JOURNAL_DATA"


def test_commander_refresh_rejects_unreadable_journal_dir(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    journal_dir = tmp_path / "journals"
    journal_dir.mkdir()
    monkeypatch.setattr(journals.os, "access", lambda *args, **kwargs: False)
    response = client.post(
        "/api/commander/refresh", json={"journal_dir": str(journal_dir)}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "JOURNAL_DIR_NOT_READABLE"


def test_commander_import_variants_and_errors(client: TestClient) -> None:
    payload = {
        "materials": _materials_event(
            "2026-12-29T18:58:21Z",
            [
                ("nickel", "raw", 6),
                ("scandatabanks", "encoded", 12),
            ],
        ),
        "engineer_progress": {
            "event": "EngineerProgress",
            "timestamp": "2026-12-29T18:58:23Z",
            "Engineers": [
                {
                    "Engineer": 'Tod "The Blaster" McQuinn',
                    "EngineerID": 300260,
                    "Progress": "Unlocked",
                    "Rank": 3,
                    "RankProgress": 2,
                },
                {
                    "Engineer": "The Sarge",
                    "EngineerID": 300040,
                    "Rank": 2,
                    "RankProgress": 5,
                },
            ],
        },
        "loadout": {
            "event": "Loadout",
            "timestamp": "2026-12-29T20:54:55Z",
            "Ship": "krait_mkii",
            "ShipIdent": "TA-27K",
            "ShipName": "Krait mk ii ingenieriz",
            "Modules": [{"Slot": "LargeHardpoint1", "Item": "hpt_multicannon_fixed_large"}],
        },
    }
    response = client.post("/api/commander/import", json=payload)
    assert response.status_code == 201, response.text
    snapshot = response.json()["snapshot"]
    assert snapshot["source"] == "upload"
    assert snapshot["journal_dir"] is None
    assert snapshot["materials_count"] == 2
    engineers = {row["ed_id"]: row for row in snapshot["engineers"]}
    assert engineers[300260]["status"] == "unlocked"
    assert engineers[300040]["status"] == "unlocked"
    assert engineers[300040]["raw_progress"] is None
    assert engineers[300040]["in_catalog"] is True

    # Lista directa: gana el timestamp más reciente de Materials y se ignoran desconocidos.
    events = [
        _materials_event("2026-12-29T18:00:00Z", [("nickel", "raw", 1)]),
        {"event": "Fileheader", "timestamp": "2026-12-29T18:00:01Z"},
        _materials_event("2026-12-29T18:58:21Z", [("nickel", "raw", 7)]),
    ]
    response = client.post("/api/commander/import", json=events)
    assert response.status_code == 201, response.text
    snapshot = response.json()["snapshot"]
    assert snapshot["id"] == 2
    assert snapshot["materials_count"] == 1
    materials = client.get("/api/commander/materials").json()["materials"]
    assert materials[0]["key"] == "nickel"
    assert materials[0]["count"] == 7

    wrapped = client.post(
        "/api/commander/import",
        json={
            "events": [
                {
                    "event": "Materials",
                    "timestamp": "2026-12-29T19:00:00Z",
                    "Raw": [{"Name": "iron", "Count": 3}],
                }
            ]
        },
    )
    assert wrapped.status_code == 201
    assert wrapped.json()["snapshot"]["materials_at"] == "2026-12-29T19:00:00Z"

    invalid_list = client.post(
        "/api/commander/import",
        json=[{"event": "Materials"}, "not-an-object"],
    )
    assert invalid_list.status_code == 422
    assert invalid_list.json()["error"]["code"] == "INVALID_EVENT"

    missing_event = client.post("/api/commander/import", json={"materials": {}})
    assert missing_event.status_code == 422
    assert missing_event.json()["error"]["code"] == "INVALID_EVENT"

    unknown_only = client.post(
        "/api/commander/import", json={"events": [{"event": "Fileheader"}]}
    )
    assert unknown_only.status_code == 422
    assert unknown_only.json()["error"]["code"] == "EMPTY_SNAPSHOT"

    empty = client.post("/api/commander/import", json={})
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "EMPTY_SNAPSHOT"

    bad_wrapper = client.post("/api/commander/import", json={"materials": "oops"})
    assert bad_wrapper.status_code == 422
    assert bad_wrapper.json()["error"]["code"] == "INVALID_EVENT"


def test_settings_validation(client: TestClient, tmp_path: Path) -> None:
    initial = client.get("/api/settings")
    assert initial.status_code == 200
    body = initial.json()
    assert set(body) == {"journal_dir", "include_colonia_default", "port"}
    assert body["include_colonia_default"] is False
    assert body["port"] == 8788

    journal_dir = tmp_path / "journals"
    journal_dir.mkdir()
    updated = client.put(
        "/api/settings",
        json={"journal_dir": str(journal_dir), "include_colonia_default": True},
    )
    assert updated.status_code == 200
    assert updated.json()["journal_dir"] == str(journal_dir)
    assert updated.json()["include_colonia_default"] is True
    assert updated.json()["port"] == 8788
    assert client.get("/api/health").json()["journal_dir"]["readable"] is True

    missing = client.put(
        "/api/settings", json={"journal_dir": str(tmp_path / "missing")}
    )
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "JOURNAL_DIR_NOT_FOUND"
    assert client.get("/api/settings").json()["journal_dir"] == str(journal_dir)

    blank = client.put("/api/settings", json={"journal_dir": "   "})
    assert blank.status_code == 400
    assert blank.json()["error"]["code"] == "JOURNAL_DIR_NOT_FOUND"

    read_only = client.put("/api/settings", json={"port": 9000})
    assert read_only.status_code == 422
    assert read_only.json()["error"]["code"] == "VALIDATION_ERROR"

    extra = client.put("/api/settings", json={"unexpected": True})
    assert extra.status_code == 422

    unchanged = client.put("/api/settings", json={})
    assert unchanged.status_code == 200
    assert unchanged.json()["journal_dir"] == str(journal_dir)
    assert unchanged.json()["include_colonia_default"] is True


def test_e5_full_flow_golden_and_plan_recalculation(
    client: TestClient, tmp_path: Path
) -> None:
    journal_dir = tmp_path / "journals"
    loadout = {
        "event": "Loadout",
        "timestamp": "2026-12-29T20:54:55Z",
        "Ship": "krait_mkii",
        "ShipIdent": "TA-27K",
        "ShipName": "Krait mk ii ingenieriz",
        "Modules": [],
    }
    _write_journal(
        journal_dir,
        "Journal.2026-12-29T18.58.21.01.log",
        [
            _materials_event("2026-12-29T18:58:21Z", GOLDEN_MATERIALS),
            _golden_engineer_progress(),
            loadout,
        ],
    )
    assert (
        client.put("/api/settings", json={"journal_dir": str(journal_dir)}).status_code
        == 200
    )
    refreshed = client.post("/api/commander/refresh", json={})
    assert refreshed.status_code == 201, refreshed.text
    snapshot = refreshed.json()["snapshot"]
    assert snapshot["materials_count"] == 45
    assert snapshot["engineers_count"] == 10

    import_golden_build(client)
    plan = client.get("/api/builds/1/plan").json()
    assert plan["assumptions"]["snapshot_id"] == snapshot["id"]
    assert plan["assumptions"]["materials_at"] == "2026-12-29T18:58:21Z"
    assert plan["assumptions"]["engineers_at"] == "2026-12-29T18:58:23Z"
    assert plan["summary"] == {
        "engineered_modules": 9,
        "blueprint_groups": 5,
        "engineers_required": 4,
        "engineers_total": 9,
        "engineers_in_unlock_order": 7,
        "engineers_locked": 7,
        "engineers_rank_insufficient": 1,
        "materials": {"types_needed": 41, "types_missing": 33, "covered": 8},
        "unlock_materials_missing": 1,
    }
    assert plan["unlock_order"] == [
        "liz-ryder",
        "hera-tani",
        "broo-tarquin",
        "selene-jean",
        "didi-vatermann",
        "lei-cheung",
        "ram-tah",
    ]

    full_inventory = [
        (item["key"], item["kind"], 1000)
        for item in plan["materials"]["totals"]
    ] + [("scandatabanks", "encoded", 1000)]
    _write_journal(
        journal_dir,
        "Journal.2026-12-30T10.00.00.01.log",
        [
            _materials_event("2026-12-30T10:00:00Z", full_inventory),
            {
                "event": "EngineerProgress",
                "timestamp": "2026-12-30T10:00:01Z",
                "Engineers": [
                    {
                        "Engineer": 'Tod "The Blaster" McQuinn',
                        "EngineerID": 300260,
                        "Progress": "Unlocked",
                        "Rank": 5,
                        "RankProgress": 50,
                    },
                    {
                        "Engineer": "The Dweller",
                        "EngineerID": 300180,
                        "Progress": "Unlocked",
                        "Rank": 3,
                        "RankProgress": 40,
                    },
                ],
            },
        ],
    )
    refreshed_again = client.post("/api/commander/refresh", json={})
    assert refreshed_again.status_code == 201, refreshed_again.text
    assert refreshed_again.json()["snapshot"]["id"] == snapshot["id"] + 1

    plan = client.get("/api/builds/1/plan").json()
    assert plan["assumptions"]["snapshot_id"] == snapshot["id"] + 1
    assert plan["summary"]["materials"] == {
        "types_needed": 41,
        "types_missing": 0,
        "covered": 41,
    }
    assert plan["summary"]["unlock_materials_missing"] == 0
    assert plan["summary"]["engineers_rank_insufficient"] == 0
    engineers = {item["id"]: item for item in plan["engineers"]}
    assert engineers["tod-mcquinn"]["rank_ok"] is True
    assert engineers["tod-mcquinn"]["steps"] == []
    assert engineers["the-dweller"]["referral_ready"] is True
    assert engineers["the-dweller"]["steps"] == []
