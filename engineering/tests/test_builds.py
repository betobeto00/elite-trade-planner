from __future__ import annotations

import base64
import gzip
import json
from typing import Any

from fastapi.testclient import TestClient

from app import db

EDSY_L_URL = (
    "https://edsy.org/#/L=KE0jAx4R0H4C0S20,"
    "HgAG0BH_W0HgAG0BI_W0HgAG0BH_W0EjGG03P_W0EjGG03P_W0,"
    "DBwI09L_W0DBwG09L_W0CjwH02G_W0CzYG05G_W0,"
    "9onnW9rAP5I_W0ABkH03K_W0APomh3suK5I_W0Adtmd1TTC4ZP00AsOH03G_W0BAEG07L_W0"
    "BOmH03G_W0Bcg10,,7Um007jwH031_W01rq307iMJ031_W023uG05G_W02Hz002Hz1012GG03G_W0"
    "0nFY3DC,Krait_0mk_0ii_0ingenieriz,TA_D27K"
)


def _edsy_url(loadout: dict[str, Any]) -> str:
    raw = json.dumps(loadout, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    encoded = base64.urlsafe_b64encode(gzip.compress(raw)).decode("ascii").rstrip("=")
    return f"https://edsy.org/#/I={encoded}"


def _golden_modules() -> list[dict[str, Any]]:
    return [
        {
            "Slot": "LargeHardpoint1",
            "Item": "hpt_multicannon_fixed_large",
            "Engineering": {
                "BlueprintName": "Weapon_Overcharged",
                "Level": 5,
                "ExperimentalEffect": "special_multicannon_autoloader",
                "Engineer": 'Tod "The Blaster" McQuinn',
                "EngineerID": 300260,
            },
        },
        {
            "Slot": "LargeHardpoint2",
            "Item": "hpt_multicannon_fixed_large",
            "Engineering": {
                "BlueprintName": "Weapon_Overcharged",
                "Level": 5,
                "ExperimentalEffect": "special_multicannon_autoloader",
                "Engineer": 'Tod "The Blaster" McQuinn',
                "EngineerID": 300260,
            },
        },
        {
            "Slot": "LargeHardpoint3",
            "Item": "hpt_multicannon_fixed_large",
            "Engineering": {
                "BlueprintName": "Weapon_Overcharged",
                "Level": 5,
                "ExperimentalEffect": "special_multicannon_corrosiveshell",
                "Engineer": 'Tod "The Blaster" McQuinn',
                "EngineerID": 300260,
            },
        },
        {
            "Slot": "MediumHardpoint1",
            "Item": "hpt_beamlaser_fixed_medium",
            "Engineering": {
                "BlueprintName": "Weapon_Efficient",
                "Level": 5,
                "ExperimentalEffect": "special_beamlaser_thermalvent",
                "Engineer": "Broo Tarquin",
                "EngineerID": 300030,
            },
        },
        {
            "Slot": "MediumHardpoint2",
            "Item": "hpt_beamlaser_fixed_medium",
            "Engineering": {
                "BlueprintName": "Weapon_Efficient",
                "Level": 5,
                "ExperimentalEffect": "special_beamlaser_thermalvent",
                "Engineer": "Broo Tarquin",
                "EngineerID": 300030,
            },
        },
        {
            "Slot": "TinyHardpoint1",
            "Item": "hpt_shieldbooster_size0_class5",
            "Engineering": {
                "BlueprintName": "ShieldBooster_ResistanceAugmented",
                "Level": 5,
                "ExperimentalEffect": "special_shieldbooster_supercapacitor",
            },
        },
        {
            "Slot": "TinyHardpoint2",
            "Item": "hpt_shieldbooster_size0_class5",
            "Engineering": {
                "BlueprintName": "ShieldBooster_ResistanceAugmented",
                "Level": 5,
                "ExperimentalEffect": "special_shieldbooster_supercapacitor",
            },
        },
        {
            "Slot": "TinyHardpoint3",
            "Item": "hpt_heatsinklauncher_size0_class1",
            "Engineering": {
                "BlueprintName": "HeatSink_AmmoCapacity",
                "Level": 1,
            },
        },
        {
            "Slot": "TinyHardpoint4",
            "Item": "hpt_pointdefence_size0_class1",
            "Engineering": {
                "BlueprintName": "PointDefence_Lightweight",
                "Level": 5,
            },
        },
    ]


def _golden_loadout() -> dict[str, Any]:
    return {
        "event": "Loadout",
        "Ship": "krait_mkii",
        "ShipIdent": "TA-27K",
        "ShipName": "Krait mk ii ingenieriz",
        "Modules": _golden_modules(),
    }


def test_import_edsy_golden_build_and_crud(client: TestClient) -> None:
    response = client.post(
        "/api/builds/import",
        json={
            "name": "Krait mk ii ingenieriz",
            "source_format": "edsy_url",
            "payload": _edsy_url(_golden_loadout()),
        },
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert build["id"] == 1
    assert build["name"] == "Krait mk ii ingenieriz"
    assert build["ship_type"] == "krait_mkii"
    assert build["ship_ident"] == "TA-27K"
    assert build["ship_name"] == "Krait mk ii ingenieriz"
    assert build["source_format"] == "edsy_url"
    assert build["warnings"] == []
    assert build["unmatched"] == []
    assert len(build["modules"]) == 9

    multi = build["modules"][0]
    assert multi == {
        "slot": "LargeHardpoint1",
        "item_symbol": "hpt_multicannon_fixed_large",
        "module_type": "Multi-cannon",
        "display_name": "Multi-cannon 3C/F",
        "size": 3,
        "class": None,
        "rating": "C",
        "engineering": {
            "blueprint_id": "multi-cannon-overcharged-weapon",
            "blueprint_name": "Overcharged Weapon",
            "target_grade": 5,
            "experimental_id": "multi-cannon-auto-loader",
            "experimental_name": "Auto Loader",
            "declared_engineer_id": "tod-mcquinn",
        },
        "unmatched_reason": None,
    }
    assert build["modules"][2]["engineering"]["experimental_id"] == (
        "multi-cannon-corrosive-shell"
    )
    beam = build["modules"][3]
    assert beam["module_type"] == "Beam Laser"
    assert beam["display_name"] == "Beam Laser 2D/F"
    assert beam["engineering"]["blueprint_id"] == "beam-laser-efficient-weapon"
    assert beam["engineering"]["experimental_id"] == "beam-laser-thermal-vent"
    assert beam["engineering"]["declared_engineer_id"] == "broo-tarquin"
    booster = build["modules"][5]
    assert booster["display_name"] == "Shield Booster 0A"
    assert booster["class"] == 5
    assert booster["rating"] == "A"
    assert booster["engineering"]["blueprint_id"] == (
        "shield-booster-resistance-augmented"
    )
    assert booster["engineering"]["experimental_id"] == "shield-booster-super-capacitor"
    heat_sink = build["modules"][7]
    assert heat_sink["module_type"] == "Heat Sink Launcher"
    assert heat_sink["size"] == 0
    assert heat_sink["engineering"]["blueprint_id"] == (
        "heat-sink-launcher-ammo-capacity"
    )
    assert heat_sink["engineering"]["target_grade"] == 1
    point_defence = build["modules"][8]
    assert point_defence["module_type"] == "Point Defence"
    assert point_defence["size"] == 0
    assert point_defence["rating"] == "I"
    assert point_defence["engineering"]["blueprint_id"] == "point-defence-lightweight"

    listing = client.get("/api/builds").json()["builds"]
    assert listing == [
        {
            "id": 1,
            "name": "Krait mk ii ingenieriz",
            "ship_type": "krait_mkii",
            "ship_ident": "TA-27K",
            "source_format": "edsy_url",
            "modules_count": 9,
            "engineered_count": 9,
            "created_at": build["created_at"],
            "updated_at": build["created_at"],
        }
    ]

    fetched = client.get("/api/builds/1")
    assert fetched.status_code == 200
    assert fetched.json()["build"] == build

    renamed = client.patch("/api/builds/1", json={"name": "  Krait renombrada  "})
    assert renamed.status_code == 200
    assert renamed.json()["build"]["name"] == "Krait renombrada"
    assert renamed.json()["build"]["modules"] == build["modules"]
    assert client.patch("/api/builds/1", json={"name": ""}).status_code == 422
    assert client.patch("/api/builds/1", json={"name": "   "}).status_code == 422

    deleted = client.delete("/api/builds/1")
    assert deleted.status_code == 204
    assert deleted.content == b""
    missing = client.get("/api/builds/1")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "BUILD_NOT_FOUND"
    assert client.patch("/api/builds/1", json={"name": "x"}).status_code == 404
    assert client.delete("/api/builds/1").status_code == 404


def test_import_edsy_fragment_with_encoded_padding(client: TestClient) -> None:
    url = _edsy_url(_golden_loadout())
    fragment = "#/I=" + base64.urlsafe_b64encode(
        gzip.compress(
            json.dumps(_golden_loadout(), separators=(",", ":")).encode("utf-8")
        )
    ).decode("ascii").replace("=", "%3D")
    response = client.post(
        "/api/builds/import",
        json={
            "name": "Fragmento",
            "source_format": "edsy_url",
            "payload": fragment,
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["build"]["modules"][0]["item_symbol"] == (
        "hpt_multicannon_fixed_large"
    )
    assert url.startswith("https://edsy.org/#/I=")


def test_import_edsy_hash_link_current_format(client: TestClient) -> None:
    response = client.post(
        "/api/builds/import",
        json={
            "name": "Krait mk ii ingenieriz",
            "source_format": "edsy_url",
            "payload": EDSY_L_URL,
        },
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert build["ship_type"] == "krait_mkii"
    assert build["ship_ident"] == "TA-27K"
    assert build["ship_name"] == "Krait mk ii ingenieriz"
    assert len(build["modules"]) == 27
    assert sum(1 for m in build["modules"] if m["engineering"]) == 20
    assert build["unmatched"] == [
        {
            "slot": "Slot05_Size4",
            "item_symbol": "int_modulereinforcement_size4_class2",
            "reason": "unknown_blueprint",
        }
    ]
    by_slot = {module["slot"]: module for module in build["modules"]}
    assert by_slot["CargoHatch"]["module_type"] == "Cargo Hatch"
    assert by_slot["LargeHardpoint1"]["engineering"] == {
        "blueprint_id": "multi-cannon-overcharged-weapon",
        "blueprint_name": "Overcharged Weapon",
        "target_grade": 5,
        "experimental_id": "multi-cannon-auto-loader",
        "experimental_name": "Auto Loader",
        "declared_engineer_id": None,
    }
    assert by_slot["MediumHardpoint1"]["engineering"]["experimental_id"] == (
        "beam-laser-thermal-vent"
    )
    assert by_slot["TinyHardpoint1"]["engineering"]["experimental_id"] == (
        "shield-booster-super-capacitor"
    )
    assert by_slot["Armour"]["engineering"]["blueprint_id"] == "armour-heavy-duty"
    assert by_slot["Armour"]["engineering"]["experimental_id"] == "armour-deep-plating"
    assert by_slot["MainEngines"]["engineering"]["blueprint_id"] == (
        "thrusters-dirty-drive-tuning"
    )
    assert by_slot["FrameShiftDrive"]["engineering"]["blueprint_id"] == (
        "frame-shift-drive-increased-fsd-range"
    )
    assert by_slot["FrameShiftDrive"]["engineering"]["experimental_id"] == (
        "frame-shift-drive-mass-manager"
    )
    assert by_slot["FuelTank"]["display_name"] == "Fuel Tank 5C"
    assert by_slot["Slot03_Size5"]["module_type"] == "Fighter Hangar"


def test_import_edsy_export_json_wrapper(client: TestClient) -> None:
    loadout = json.loads(json.dumps(_golden_loadout()))
    loadout["Modules"][0]["Engineering"]["ExperimentalEffect"] = "special_auto_loader"
    wrapper = {
        "header": {"appName": "EDSY", "appVersion": 425009902},
        "data": loadout,
    }
    response = client.post(
        "/api/builds/import",
        json={
            "name": "EDSY JSON",
            "source_format": "edsy_url",
            "payload": json.dumps(wrapper),
        },
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert build["warnings"] == []
    assert build["unmatched"] == []
    assert len(build["modules"]) == 9
    assert build["modules"][0]["engineering"]["experimental_id"] == (
        "multi-cannon-auto-loader"
    )

    slef_response = client.post(
        "/api/builds/import",
        json={
            "name": "SLEF EDSY",
            "source_format": "slef",
            "payload": [wrapper],
        },
    )
    assert slef_response.status_code == 201, slef_response.text
    slef_build = slef_response.json()["build"]
    assert slef_build["warnings"] == []
    assert len(slef_build["modules"]) == 9


def test_import_slef_and_journal_with_aliases(client: TestClient) -> None:
    slef = {
        "ShipType": "Krait Mk II",
        "ShipIdent": "TA-27K",
        "ShipName": "Krait mk ii ingenieriz",
        "Modules": [
            {
                "Slot": "LargeHardpoint1",
                "Item": "hpt_multicannon_fixed_large",
                "Engineering": {
                    "BlueprintName": "Weapon_Overcharged",
                    "Level": 5,
                    "ExperimentalEffect": "Auto Loader",
                    "Engineer": 'Tod "The Blaster" McQuinn',
                },
            },
            {
                "Slot": "TinyHardpoint1",
                "Item": "hpt_shieldbooster_size0_class5",
                "Engineering": {
                    "BlueprintName": "Shield Booster Resistance Augmented",
                    "Level": 5,
                    "ExperimentalEffect": "Super Capacitors",
                },
            },
        ],
    }
    response = client.post(
        "/api/builds/import",
        json={"name": "SLEF", "source_format": "slef", "payload": slef},
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert build["ship_type"] == "krait_mkii"
    assert build["source_format"] == "slef"
    assert build["warnings"] == []
    assert build["modules"][0]["engineering"]["blueprint_id"] == (
        "multi-cannon-overcharged-weapon"
    )
    assert build["modules"][0]["engineering"]["experimental_id"] == (
        "multi-cannon-auto-loader"
    )
    assert build["modules"][0]["engineering"]["declared_engineer_id"] == "tod-mcquinn"
    assert build["modules"][1]["engineering"]["blueprint_id"] == (
        "shield-booster-resistance-augmented"
    )
    assert build["modules"][1]["engineering"]["experimental_id"] == (
        "shield-booster-super-capacitor"
    )

    journal = _golden_loadout()
    response = client.post(
        "/api/builds/import",
        json={
            "name": "Journal",
            "source_format": "journal_loadout",
            "payload": journal,
        },
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert build["source_format"] == "journal_loadout"
    assert len(build["modules"]) == 9
    assert build["modules"][0]["engineering"]["declared_engineer_id"] == "tod-mcquinn"


def test_import_normalized_golden_build(client: TestClient) -> None:
    payload = {
        "ship": "Krait Mk II",
        "ident": "TA-27K",
        "name": "Krait mk ii ingenieriz",
        "hardpoints": [
            "2× 3C/F Multi-cannon (Overcharged G5, Auto Loader)",
            "1× 3C/F Multi-cannon (Overcharged G5, Corrosive Shell)",
            "2× 2D/F Beam Laser (Efficient G5, Thermal Vent)",
        ],
        "utilities": [
            "2× 0A Shield Booster (Resistance Augmented G5, Super Capacitors)",
            "1× 0I Heat Sink Launcher (Ammo Capacity G1)",
            "1× 0I/T Point Defence (Lightweight G5)",
        ],
    }
    response = client.post(
        "/api/builds/import",
        json={"source_format": "normalized", "payload": payload},
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert build["name"] == "Krait mk ii ingenieriz"
    assert build["ship_type"] == "krait_mkii"
    assert build["ship_ident"] == "TA-27K"
    assert build["source_format"] == "normalized"
    assert build["warnings"] == []
    assert build["unmatched"] == []
    assert len(build["modules"]) == 9
    assert [module["slot"] for module in build["modules"]] == [
        "LargeHardpoint1",
        "LargeHardpoint2",
        "LargeHardpoint3",
        "MediumHardpoint1",
        "MediumHardpoint2",
        "TinyHardpoint1",
        "TinyHardpoint2",
        "TinyHardpoint3",
        "TinyHardpoint4",
    ]
    assert [
        module["engineering"]["blueprint_id"] for module in build["modules"]
    ] == [
        "multi-cannon-overcharged-weapon",
        "multi-cannon-overcharged-weapon",
        "multi-cannon-overcharged-weapon",
        "beam-laser-efficient-weapon",
        "beam-laser-efficient-weapon",
        "shield-booster-resistance-augmented",
        "shield-booster-resistance-augmented",
        "heat-sink-launcher-ammo-capacity",
        "point-defence-lightweight",
    ]
    assert [
        module["engineering"]["experimental_id"] for module in build["modules"]
    ] == [
        "multi-cannon-auto-loader",
        "multi-cannon-auto-loader",
        "multi-cannon-corrosive-shell",
        "beam-laser-thermal-vent",
        "beam-laser-thermal-vent",
        "shield-booster-super-capacitor",
        "shield-booster-super-capacitor",
        None,
        None,
    ]
    assert build["modules"][0]["display_name"] == "Multi-cannon 3C/F"
    assert build["modules"][3]["display_name"] == "Beam Laser 2D/F"
    assert build["modules"][5]["display_name"] == "Shield Booster 0A"
    assert build["modules"][7]["display_name"] == "Heat Sink Launcher 0I"
    assert build["modules"][8]["display_name"] == "Point Defence 0I/T"


def test_normalized_unmatched_items_are_saved_with_warnings(client: TestClient) -> None:
    payload = {
        "ship": "krait_mkii",
        "modules": [
            {
                "slot": "Slot1",
                "item_symbol": "hpt_unknown_thing",
                "engineering": {"blueprint": "Mystery", "grade": 5},
            },
            {
                "slot": "Slot2",
                "item_symbol": "hpt_multicannon_fixed_large",
                "engineering": {
                    "blueprint": "Mystery Blueprint",
                    "grade": 5,
                    "experimental": "Mystery Effect",
                    "engineer": "Nobody",
                },
            },
            {
                "slot": "Slot3",
                "item_symbol": "hpt_beamlaser_fixed_medium",
            },
        ]
    }
    response = client.post(
        "/api/builds/import",
        json={"name": "Parcial", "source_format": "normalized", "payload": payload},
    )
    assert response.status_code == 201, response.text
    build = response.json()["build"]
    assert len(build["modules"]) == 3
    assert build["modules"][0]["unmatched_reason"] == "unknown_module"
    assert build["modules"][0]["engineering"]["blueprint_id"] is None
    assert build["modules"][1]["unmatched_reason"] == (
        "unknown_blueprint,unknown_experimental"
    )
    assert build["modules"][2]["engineering"] is None
    reasons = [(item["reason"], item["slot"]) for item in build["unmatched"]]
    assert ("unknown_module", "Slot1") in reasons
    assert ("unknown_blueprint", "Slot2") in reasons
    assert ("unknown_experimental", "Slot2") in reasons
    assert any("Nobody" in warning for warning in build["warnings"])
    assert any("Mystery Blueprint" in warning for warning in build["warnings"])


def test_import_errors_have_typed_codes(client: TestClient) -> None:
    def post(source_format: str, payload: Any) -> dict[str, Any]:
        response = client.post(
            "/api/builds/import",
            json={
                "name": "Error",
                "source_format": source_format,
                "payload": payload,
            },
        )
        return response

    invalid_url = post("edsy_url", "https://edsy.org/")
    assert invalid_url.status_code == 400
    assert invalid_url.json()["error"]["code"] == "INVALID_URL"

    invalid_b64 = post("edsy_url", "https://edsy.org/#/I=%%%")
    assert invalid_b64.status_code == 400
    assert invalid_b64.json()["error"]["code"] == "INVALID_PAYLOAD"

    not_gzip = post(
        "edsy_url",
        "https://edsy.org/#/I="
        + base64.urlsafe_b64encode(b"not gzip").decode("ascii").rstrip("="),
    )
    assert not_gzip.status_code == 400
    assert not_gzip.json()["error"]["code"] == "INVALID_PAYLOAD"

    bad_json = post(
        "edsy_url",
        "https://edsy.org/#/I="
        + base64.urlsafe_b64encode(gzip.compress(b"not json")).decode("ascii").rstrip("="),
    )
    assert bad_json.status_code == 400
    assert bad_json.json()["error"]["code"] == "INVALID_PAYLOAD"

    bad_slef = post("slef", ["not", "an", "object"])
    assert bad_slef.status_code == 400
    assert bad_slef.json()["error"]["code"] == "INVALID_PAYLOAD"

    bad_event = post(
        "journal_loadout",
        {"event": "Materials", "Ship": "krait_mkii", "Modules": []},
    )
    assert bad_event.status_code == 400
    assert bad_event.json()["error"]["code"] == "INVALID_PAYLOAD"

    empty = post("slef", {"Ship": "krait_mkii", "Modules": []})
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "EMPTY_BUILD"

    empty_normalized = post("normalized", {"ship": "krait_mkii", "hardpoints": []})
    assert empty_normalized.status_code == 422
    assert empty_normalized.json()["error"]["code"] == "EMPTY_BUILD"

    unsupported = post("edsy", {})
    assert unsupported.status_code == 422
    assert unsupported.json()["error"]["code"] == "UNSUPPORTED_FORMAT"

    wrong_url_type = post("edsy_url", {"not": "a string"})
    assert wrong_url_type.status_code == 400
    assert wrong_url_type.json()["error"]["code"] == "INVALID_PAYLOAD"

    too_large = post(
        "normalized",
        {"ship": "krait_mkii", "hardpoints": ["x" * (2 * 1024 * 1024 + 100)]},
    )
    assert too_large.status_code == 422
    assert too_large.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

    bad_grade = post(
        "normalized",
        {
            "ship": "krait_mkii",
            "modules": [
                {
                    "slot": "Slot1",
                    "item_symbol": "hpt_multicannon_fixed_large",
                    "engineering": {
                        "blueprint": "Overcharged",
                        "grade": 9,
                    },
                }
            ],
        },
    )
    assert bad_grade.status_code == 201
    module = bad_grade.json()["build"]["modules"][0]
    assert module["engineering"]["blueprint_id"] == "multi-cannon-overcharged-weapon"
    assert module["engineering"]["target_grade"] is None
    assert module["unmatched_reason"] == "invalid_grade"


def test_import_persists_build_for_catalog_conflict_checks(client: TestClient) -> None:
    response = client.post(
        "/api/builds/import",
        json={
            "name": "Persistida",
            "source_format": "edsy_url",
            "payload": _edsy_url(_golden_loadout()),
        },
    )
    assert response.status_code == 201
    with db.connection() as conn:
        row = conn.execute(
            "SELECT blueprint_id FROM build_modules WHERE build_id = 1 ORDER BY id LIMIT 1"
        ).fetchone()
        assert row["blueprint_id"] == "multi-cannon-overcharged-weapon"
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM build_modules WHERE build_id = 1"
        ).fetchone()["n"]
        assert count == 9
