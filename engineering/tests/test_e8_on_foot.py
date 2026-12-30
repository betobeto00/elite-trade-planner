from __future__ import annotations

from fastapi.testclient import TestClient

from app import db
from app.catalog_loader import load_seed


def test_on_foot_catalog_loads_materials_blueprints_and_engineers(
    client: TestClient,
) -> None:
    seed = load_seed()
    on_foot = [row for row in seed.blueprints if row["domain"] == "on_foot"]
    assert len(on_foot) == 34
    assert {row["module_type"] for row in on_foot} == {"Suit", "Weapon"}
    assert all(row["max_grade"] == 1 for row in on_foot)
    assert len([row for row in seed.engineers if row["domain"] == "on_foot"]) == 9

    materials = client.get("/api/materials").json()["materials"]
    by_key = {row["key"]: row for row in materials}
    assert by_key["weaponinventory"]["kind"] == "encoded"
    assert by_key["weaponinventory"]["display_name"] == "Weapon Inventory"
    assert by_key["weaponinventory"]["origin_notes"] == "Planetary Settlement; Mission reward"
    assert by_key["agriculturalprocesssample"]["kind"] == "manufactured"
    assert by_key["agriculturalprocesssample"]["group"] == "Item"
    assert by_key["aerogel"]["origin_notes"] == "Planetary Settlement"

    engineers = client.get("/api/engineers").json()["engineers"]
    hero = next(row for row in engineers if row["id"] == "hero-ferrari")
    assert hero["domain"] == "on_foot"
    assert hero["max_grade_offered"] == 1


def test_on_foot_normalized_build_plans_with_on_foot_engineers(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/builds/import",
        json={
            "source_format": "normalized",
            "payload": {
                "name": "Traje de prueba",
                "ship": "on_foot",
                "modules": [
                    {
                        "slot": "Suit",
                        "item_symbol": "suit",
                        "engineering": {
                            "blueprint": "Extra backpack capacity",
                            "grade": 1,
                        },
                    },
                    {
                        "slot": "PrimaryWeapon1",
                        "item_symbol": "weapon",
                        "engineering": {
                            "blueprint": "Greater range (Manticore plasma)",
                            "grade": 1,
                            "engineer": "Wellington Beck",
                        },
                    },
                ],
            },
        },
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert build["ship_type"] == "on_foot"

    with db.connection() as conn:
        conn.execute(
            """
            INSERT INTO commander_snapshots(captured_at, source)
            VALUES ('2026-12-30T10:00:00Z', 'upload')
            """
        )
        conn.commit()

    plan = client.get("/api/builds/1/plan").json()
    assert plan["unmatched"] == []
    assert [module["module_type"] for module in plan["modules"]] == ["Suit", "Weapon"]
    assert [module["engineer"]["id"] for module in plan["modules"]] == [
        "domino-green",
        "wellington-beck",
    ]
    on_foot_ids = {
        "domino-green",
        "hero-ferrari",
        "jude-navarro",
        "kit-fowler",
        "oden-geiger",
        "terra-velasquez",
        "uma-laszlo",
        "wellington-beck",
        "yarden-bond",
    }
    assert all(
        engineer["id"] in on_foot_ids
        for module in plan["modules"]
        for engineer in [
            module["engineer"],
            *module["alternatives"],
        ]
    )
    totals = {row["key"]: row["needed"] for row in plan["materials"]["totals"]}
    assert totals == {
        "chemicalformulae": 10,
        "chemicalinventory": 10,
        "digitaldesigns": 10,
        "electricalfuse": 5,
        "electromagnet": 10,
        "epoxyadhesive": 10,
        "memorychip": 5,
        "mineralsurvey": 15,
        "motor": 5,
        "weaponinventory": 10,
    }
    assert plan["materials"]["covered"] == []
    assert plan["summary"]["engineered_modules"] == 2
    assert plan["summary"]["materials"]["types_missing"] == 10
