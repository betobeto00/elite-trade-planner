from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from test_commander import _materials_event, _write_journal
from test_plan import GOLDEN_MATERIALS, import_golden_build, insert_golden_snapshot

from app import db
from app.services import rank_upgrade

FIXTURE_JOURNAL = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "journals"
    / "Journal.2026-12-29T18.58.21.01.log"
)


def _fixture_events() -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in FIXTURE_JOURNAL.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _loadout(events: list[dict[str, Any]]) -> dict[str, Any]:
    for event in events:
        if event.get("event") == "Loadout":
            return event
    raise AssertionError("El fixture no contiene Loadout")


def _refresh_with_events(
    client: TestClient, tmp_path: Path, events: list[dict[str, Any]]
) -> dict[str, Any]:
    journal_dir = tmp_path / "journals"
    _write_journal(
        journal_dir,
        "Journal.2026-12-29T18.58.21.01.log",
        events,
    )
    response = client.put(
        "/api/settings", json={"journal_dir": str(journal_dir)}
    )
    assert response.status_code == 200, response.text
    refreshed = client.post("/api/commander/refresh", json={})
    assert refreshed.status_code == 201, refreshed.text
    return refreshed.json()["snapshot"]


def _plan(client: TestClient, *, use_loadout: bool) -> dict[str, Any]:
    query = "?use_loadout=true" if use_loadout else ""
    response = client.get(f"/api/builds/1/plan{query}")
    assert response.status_code == 200, response.text
    return response.json()


def _modular(plan: dict[str, Any], slot: str) -> dict[str, Any]:
    return next(module for module in plan["modules"] if module["slot"] == slot)


def _materials_map(module: dict[str, Any]) -> dict[str, int]:
    return {
        item["key"]: item["quantity"] for item in module["materials"]
    }


def test_plan_loadout_disabled_keeps_golden_plan(
    client: TestClient, tmp_path: Path
) -> None:
    _refresh_with_events(client, tmp_path, _fixture_events())
    import_golden_build(client)

    plan = _plan(client, use_loadout=False)

    assert plan["assumptions"]["use_loadout"] is False
    assert plan["assumptions"]["loadout_status"] == "disabled"
    assert plan["assumptions"]["loadout_at"] == "2026-12-29T20:54:55Z"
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
    assert plan["warnings"] == []
    first = plan["modules"][0]
    assert first["current_grade"] == 0
    assert first["satisfied"] is False
    assert [roll["grade"] for roll in first["rolls"]] == [1, 2, 3, 4, 5]


def test_plan_loadout_full_discount_marks_satisfied_modules(
    client: TestClient, tmp_path: Path
) -> None:
    snapshot = _refresh_with_events(client, tmp_path, _fixture_events())
    import_golden_build(client)

    plan = _plan(client, use_loadout=True)

    assert plan["assumptions"]["use_loadout"] is True
    assert plan["assumptions"]["loadout_status"] == "matched"
    assert plan["assumptions"]["loadout_at"] == snapshot["loadout_at"]
    assert plan["summary"] == {
        "engineered_modules": 9,
        "blueprint_groups": 5,
        "engineers_required": 0,
        "engineers_total": 0,
        "engineers_in_unlock_order": 0,
        "engineers_locked": 0,
        "engineers_rank_insufficient": 0,
        "materials": {"types_needed": 0, "types_missing": 0, "covered": 0},
        "unlock_materials_missing": 0,
    }
    assert plan["engineers"] == []
    assert plan["unlock_order"] == []
    assert plan["rank_upgrades"]["engineers"] == []
    assert plan["rank_upgrades"]["totals"] == []
    assert plan["rank_upgrades"]["summary"] == {
        "engineers": 0,
        "assumed_start_ranks": 0,
        "modifications": 0,
        "rolls": 0,
        "types_needed": 0,
        "types_missing": 0,
        "covered": 0,
    }
    assert plan["warnings"] == []
    for module in plan["modules"]:
        assert module["satisfied"] is True
        assert module["current_grade"] == module["target_grade"]
        assert module["rolls"] == []
        assert module["materials"] == []
        assert module["engineer"] is None
        assert module["alternatives"] == []
        assert module["experimental_already_applied"] is (
            module["experimental"] is not None
        )


def test_plan_loadout_partial_grade_and_mismatches(
    client: TestClient, tmp_path: Path
) -> None:
    events = copy.deepcopy(_fixture_events())
    modules = _loadout(events)["Modules"]
    by_slot = {module["Slot"]: module for module in modules}

    by_slot["LargeHardpoint1"]["Engineering"]["Level"] = 3
    by_slot["LargeHardpoint2"]["Engineering"]["BlueprintName"] = (
        "Weapon_LongRange"
    )
    by_slot["LargeHardpoint3"]["Engineering"].pop("ExperimentalEffect")
    by_slot["MediumHardpoint1"]["Engineering"]["ExperimentalEffect"] = (
        "special_beamlaser_oversized"
    )

    _refresh_with_events(client, tmp_path, events)
    import_golden_build(client)
    plan = _plan(client, use_loadout=True)
    assert plan["assumptions"]["loadout_status"] == "matched"

    partial = _modular(plan, "LargeHardpoint1")
    assert partial["current_grade"] == 3
    assert partial["experimental_already_applied"] is True
    assert partial["satisfied"] is False
    assert [roll["grade"] for roll in partial["rolls"]] == [4, 5]
    assert _materials_map(partial) == {
        "conductiveceramics": 4,
        "conductivepolymers": 5,
        "modifiedembeddedfirmware": 5,
        "polymercapacitors": 4,
        "zinc": 4,
        "zirconium": 5,
    }
    assert partial["engineer"]["id"] == "tod-mcquinn"

    different_blueprint = _modular(plan, "LargeHardpoint2")
    assert different_blueprint["current_grade"] == 0
    assert different_blueprint["experimental_already_applied"] is False
    assert different_blueprint["satisfied"] is False
    assert [roll["grade"] for roll in different_blueprint["rolls"]] == [
        1,
        2,
        3,
        4,
        5,
    ]
    assert different_blueprint["engineer"] is not None

    missing_experimental = _modular(plan, "LargeHardpoint3")
    assert missing_experimental["current_grade"] == 5
    assert missing_experimental["experimental_already_applied"] is False
    assert missing_experimental["satisfied"] is False
    assert missing_experimental["rolls"] == []
    assert missing_experimental["materials"]
    assert missing_experimental["engineer"] is not None

    different_experimental = _modular(plan, "MediumHardpoint1")
    assert different_experimental["current_grade"] == 5
    assert different_experimental["experimental_already_applied"] is False
    assert different_experimental["satisfied"] is False
    assert different_experimental["rolls"] == []
    assert different_experimental["materials"]
    assert different_experimental["engineer"] is not None

    untouched = _modular(plan, "MediumHardpoint2")
    assert untouched["current_grade"] == 5
    assert untouched["experimental_already_applied"] is True
    assert untouched["satisfied"] is True
    assert untouched["engineer"] is None


def test_plan_loadout_missing_warns_and_keeps_baseline(
    client: TestClient,
) -> None:
    imported = client.post(
        "/api/commander/import",
        json={
            "materials": _materials_event(
                "2026-12-29T18:58:21Z", GOLDEN_MATERIALS
            )
        },
    )
    assert imported.status_code == 201, imported.text
    import_golden_build(client)

    plan = _plan(client, use_loadout=True)

    assert plan["assumptions"]["use_loadout"] is True
    assert plan["assumptions"]["loadout_status"] == "missing"
    assert plan["summary"]["materials"]["types_needed"] == 41
    assert (
        "El snapshot no incluye Loadout; no se descuentan grados ya aplicados"
        in plan["warnings"]
    )
    first = plan["modules"][0]
    assert first["current_grade"] == 0
    assert [roll["grade"] for roll in first["rolls"]] == [1, 2, 3, 4, 5]


def test_plan_loadout_from_other_ship_warns_and_keeps_baseline(
    client: TestClient, tmp_path: Path
) -> None:
    events = copy.deepcopy(_fixture_events())
    _loadout(events)["ShipIdent"] = "OTHER-1"
    _refresh_with_events(client, tmp_path, events)
    import_golden_build(client)

    plan = _plan(client, use_loadout=True)

    assert plan["assumptions"]["use_loadout"] is True
    assert plan["assumptions"]["loadout_status"] == "ship_mismatch"
    assert plan["summary"]["materials"] == {
        "types_needed": 41,
        "types_missing": 33,
        "covered": 8,
    }
    assert (
        "El Loadout activo no coincide con la nave de la build; "
        "no se descuentan grados ya aplicados"
        in plan["warnings"]
    )
    first = plan["modules"][0]
    assert first["current_grade"] == 0
    assert [roll["grade"] for roll in first["rolls"]] == [1, 2, 3, 4, 5]


def test_rank_upgrade_model_helpers() -> None:
    assert [
        rank_upgrade.rolls_at_rank(1, rank) for rank in range(1, 6)
    ] == [5, 4, 3, 2, 1]
    assert rank_upgrade.rolls_at_rank(3, 5) == 3
    assert rank_upgrade.modifications_for_progress(0) == 0
    assert rank_upgrade.modifications_for_progress(33.34) == 1
    assert rank_upgrade.modifications_for_progress(50) == 2
    assert rank_upgrade.modifications_for_progress(66.67) == 2
    assert rank_upgrade.modifications_for_progress(66.68) == 2
    assert rank_upgrade.modifications_for_progress(67.01) == 3
    assert rank_upgrade.modifications_to_finish_rank(0) == 3
    assert rank_upgrade.modifications_to_finish_rank(2) == 3
    assert rank_upgrade.modifications_to_finish_rank(77) == 1
    assert rank_upgrade.modifications_to_finish_rank(99) == 1
    assert rank_upgrade.modifications_to_finish_rank(100) == 0


def test_plan_rank_upgrades_golden_estimation(client: TestClient) -> None:
    import_golden_build(client)
    insert_golden_snapshot()

    plan = _plan(client, use_loadout=False)
    upgrades = plan["rank_upgrades"]

    assert plan["assumptions"] == {
        "roll_model": "rank5",
        "rolls_by_grade": {"1": 1, "2": 2, "3": 3, "4": 4, "5": 5},
        "include_colonia": False,
        "from_grade": 1,
        "use_loadout": False,
        "loadout_status": "disabled",
        "loadout_at": "2026-12-29T20:54:55Z",
        "snapshot_id": 1,
        "materials_at": "2026-12-29T18:58:21Z",
        "engineers_at": "2026-12-29T18:58:23Z",
    }
    assert plan["summary"]["engineers_rank_insufficient"] == 1
    assert upgrades["model"] == "low_grade"
    assert upgrades["assumption"] == {
        "grade": 1,
        "modifications_per_rank": 3,
        "rolls_by_rank": {"1": 5, "2": 4, "3": 3, "4": 2, "5": 1},
        "note": (
            "Estimación: se completan 3 modificaciones G1 por salto de "
            "rango; las tiradas por modificación son orientativas porque "
            "la reputación exacta por tirada no está publicada."
        ),
    }
    assert upgrades["summary"] == {
        "engineers": 9,
        "assumed_start_ranks": 7,
        "modifications": 72,
        "rolls": 268,
        "types_needed": 6,
        "types_missing": 6,
        "covered": 0,
    }
    assert upgrades["warnings"] == []

    entries = {item["engineer_id"]: item for item in upgrades["engineers"]}
    assert list(entries) == sorted(entries)
    assert entries["tod-mcquinn"]["reasons"] == ["direct", "referral"]
    assert entries["tod-mcquinn"]["assumed_start_rank"] is False
    assert entries["tod-mcquinn"]["rank_start"] == 3
    assert entries["tod-mcquinn"]["progress_start"] == 2.0
    assert entries["tod-mcquinn"]["rank_target"] == 5
    assert entries["tod-mcquinn"]["progress_target"] is None
    assert entries["tod-mcquinn"]["blueprint"]["id"] == "cannon-efficient-weapon"
    assert entries["tod-mcquinn"]["modifications"] == 6
    assert entries["tod-mcquinn"]["rolls"] == 15
    assert [
        (step["rank"], step["modifications"], step["rolls"])
        for step in entries["tod-mcquinn"]["steps"]
    ] == [(3, 3, 9), (4, 3, 6)]
    assert entries["tod-mcquinn"]["materials"] == [
        {"key": "sulphur", "quantity": 15}
    ]

    dweller = entries["the-dweller"]
    assert dweller["reasons"] == ["referral"]
    assert dweller["rank_start"] == 2
    assert dweller["progress_start"] == 77.0
    assert dweller["rank_target"] == 3
    assert dweller["progress_target"] == 33.34
    assert dweller["modifications"] == 2
    assert dweller["rolls"] == 7
    assert [
        (step["rank"], step["progress_from"], step["progress_to"], step["rolls"])
        for step in dweller["steps"]
    ] == [(2, 77.0, 100.0, 4), (3, 0.0, 33.34, 3)]
    assert dweller["materials"] == [{"key": "sulphur", "quantity": 7}]

    broo = entries["broo-tarquin"]
    assert broo["reasons"] == ["direct"]
    assert broo["assumed_start_rank"] is True
    assert broo["status"] == "unknown"
    assert broo["rank_current"] is None
    assert broo["rank_start"] == 1
    assert broo["rank_target"] == 5
    assert broo["modifications"] == 12
    assert broo["rolls"] == 42
    assert broo["materials"] == [{"key": "sulphur", "quantity": 42}]

    hera = entries["hera-tani"]
    assert hera["reasons"] == ["referral"]
    assert hera["rank_target"] == 3
    assert hera["progress_target"] == 33.34
    assert hera["assumed_start_rank"] is True
    assert hera["modifications"] == 7
    assert hera["rolls"] == 30
    assert hera["materials"] == [
        {"key": "specialisedlegacyfirmware", "quantity": 30}
    ]

    totals = {item["key"]: item for item in upgrades["totals"]}
    assert totals["sulphur"]["needed"] == 64
    assert totals["sulphur"]["have"] == 0
    assert totals["sulphur"]["missing"] == 64
    assert totals["sulphur"]["engineers"] == [
        "broo-tarquin",
        "the-dweller",
        "tod-mcquinn",
    ]
    assert totals["nickel"]["needed"] == 60
    assert totals["nickel"]["have"] == 6
    assert totals["nickel"]["missing"] == 54
    assert totals["nickel"]["engineers"] == ["liz-ryder", "selene-jean"]
    assert upgrades["by_kind"] == {
        "raw": {
            "types_needed": 4,
            "types_missing": 4,
            "quantity_needed": 196,
            "quantity_missing": 190,
        },
        "manufactured": {
            "types_needed": 1,
            "types_missing": 1,
            "quantity_needed": 42,
            "quantity_missing": 42,
        },
        "encoded": {
            "types_needed": 1,
            "types_missing": 1,
            "quantity_needed": 30,
            "quantity_missing": 30,
        },
    }
    assert upgrades["covered"] == []


def test_plan_rank_upgrades_shrink_after_rank_and_inventory_change(
    client: TestClient,
) -> None:
    import_golden_build(client)
    snapshot_id = insert_golden_snapshot()

    with db.connection() as conn:
        conn.execute(
            """
            UPDATE commander_engineers
            SET rank = 5, rank_progress = 50
            WHERE snapshot_id = ? AND engineer_id = 'tod-mcquinn'
            """,
            (snapshot_id,),
        )
        conn.execute(
            """
            UPDATE commander_engineers
            SET rank = 3, rank_progress = 40
            WHERE snapshot_id = ? AND engineer_id = 'the-dweller'
            """,
            (snapshot_id,),
        )
        conn.execute(
            """
            INSERT INTO commander_materials(
                snapshot_id, material_key, category, count
            ) VALUES (?, 'sulphur', 'raw', 50)
            ON CONFLICT(snapshot_id, material_key)
            DO UPDATE SET count = 50
            """,
            (snapshot_id,),
        )
        conn.commit()

    plan = _plan(client, use_loadout=False)
    upgrades = plan["rank_upgrades"]
    entries = {item["engineer_id"]: item for item in upgrades["engineers"]}

    assert "tod-mcquinn" not in entries
    assert "the-dweller" not in entries
    assert upgrades["summary"]["engineers"] == 7
    assert upgrades["summary"]["assumed_start_ranks"] == 7
    assert upgrades["summary"]["modifications"] == 64
    assert upgrades["summary"]["rolls"] == 246
    assert upgrades["summary"]["types_needed"] == 6
    assert upgrades["summary"]["types_missing"] == 5
    assert upgrades["summary"]["covered"] == 1

    totals = {item["key"]: item for item in upgrades["totals"]}
    assert totals["sulphur"] == {
        "key": "sulphur",
        "display_name": "Sulphur",
        "display_name_en": "Sulphur",
        "kind": "raw",
        "group": "Category3",
        "rarity": "VeryCommon",
        "origin_notes": "Surface prospecting; Mining; Mining (ice rings)",
        "needed": 42,
        "have": 50,
        "missing": 0,
        "covered": True,
        "engineers": ["broo-tarquin"],
    }
    assert upgrades["covered"] == [totals["sulphur"]]
    assert entries["broo-tarquin"]["rolls"] == 42


def test_material_origins_exposed_in_catalog_and_plan(client: TestClient) -> None:
    import_golden_build(client)
    insert_golden_snapshot()

    catalog = client.get("/api/materials")
    assert catalog.status_code == 200
    catalog_materials = catalog.json()["materials"]
    assert len(catalog_materials) == 339
    assert all(row["origin_notes"] for row in catalog_materials)

    plan = client.get("/api/builds/1/plan").json()
    engineering = {item["key"]: item for item in plan["materials"]["totals"]}
    assert engineering["arsenic"]["origin_notes"] == (
        "Surface prospecting; Mining; Mission reward"
    )
    unlock = plan["unlock_materials"]["totals"][0]
    assert unlock["key"] == "scandatabanks"
    assert "Surface POI" in unlock["origin_notes"]
    rank = {item["key"]: item for item in plan["rank_upgrades"]["totals"]}
    assert rank["sulphur"]["origin_notes"] == (
        "Surface prospecting; Mining; Mining (ice rings)"
    )


def test_plan_rank_upgrades_expand_when_rank_drops(client: TestClient) -> None:
    import_golden_build(client)
    snapshot_id = insert_golden_snapshot()

    with db.connection() as conn:
        conn.execute(
            """
            UPDATE commander_engineers
            SET rank = 1, rank_progress = 0
            WHERE snapshot_id = ? AND engineer_id = 'tod-mcquinn'
            """,
            (snapshot_id,),
        )
        conn.commit()

    plan = _plan(client, use_loadout=False)
    entry = next(
        item
        for item in plan["rank_upgrades"]["engineers"]
        if item["engineer_id"] == "tod-mcquinn"
    )

    assert entry["rank_start"] == 1
    assert entry["progress_start"] == 0.0
    assert entry["assumed_start_rank"] is False
    assert entry["rank_target"] == 5
    assert [step["rank"] for step in entry["steps"]] == [1, 2, 3, 4]
    assert [step["rolls"] for step in entry["steps"]] == [15, 12, 9, 6]
    assert entry["modifications"] == 12
    assert entry["rolls"] == 42
