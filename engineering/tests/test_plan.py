from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from test_builds import _edsy_url, _golden_loadout

from app import db

GOLDEN_MATERIALS: list[tuple[str, str, int]] = [
    ("nickel", "raw", 6),
    ("chemicaldistillery", "manufactured", 6),
    ("conductiveceramics", "manufactured", 6),
    ("shieldingsensors", "manufactured", 33),
    ("focuscrystals", "manufactured", 21),
    ("protolightalloys", "manufactured", 11),
    ("highdensitycomposites", "manufactured", 15),
    ("filamentcomposites", "manufactured", 12),
    ("gridresistors", "manufactured", 3),
    ("compoundshielding", "manufactured", 15),
    ("shieldemitters", "manufactured", 27),
    ("phasealloys", "manufactured", 24),
    ("temperedalloys", "manufactured", 3),
    ("wornshieldemitters", "manufactured", 16),
    ("heatdispersionplate", "manufactured", 9),
    ("heatconductionwiring", "manufactured", 3),
    ("basicconductors", "manufactured", 6),
    ("heatresistantceramics", "manufactured", 6),
    ("galvanisingalloys", "manufactured", 12),
    ("uncutfocuscrystals", "manufactured", 9),
    ("salvagedalloys", "manufactured", 6),
    ("heatexchangers", "manufactured", 3),
    ("mechanicalcomponents", "manufactured", 6),
    ("refinedfocuscrystals", "manufactured", 6),
    ("precipitatedalloys", "manufactured", 6),
    ("fedproprietarycomposites", "manufactured", 3),
    ("conductivecomponents", "manufactured", 2),
    ("conductivepolymers", "manufactured", 3),
    ("chemicalmanipulators", "manufactured", 3),
    ("thermicalloys", "manufactured", 6),
    ("shieldsoakanalysis", "encoded", 6),
    ("decodedemissiondata", "encoded", 9),
    ("bulkscandata", "encoded", 3),
    ("fsdtelemetry", "encoded", 12),
    ("disruptedwakeechoes", "encoded", 10),
    ("shielddensityreports", "encoded", 12),
    ("scanarchives", "encoded", 3),
    ("wakesolutions", "encoded", 3),
    ("hyperspacetrajectories", "encoded", 11),
    ("archivedemissiondata", "encoded", 3),
    ("shieldpatternanalysis", "encoded", 9),
    ("emissiondata", "encoded", 3),
    ("shieldfrequencydata", "encoded", 3),
    ("compactemissionsdata", "encoded", 3),
    ("scandatabanks", "encoded", 12),
]

GOLDEN_ENGINEERS: list[tuple[int, str | None, str, str, int, float]] = [
    (300100, "felicity-farseer", "Felicity Farseer", "unlocked", 3, 12.0),
    (300160, "elvira-martuuk", "Elvira Martuuk", "unlocked", 2, 97.0),
    (300260, "tod-mcquinn", 'Tod "The Blaster" McQuinn', "unlocked", 3, 2.0),
    (300180, "the-dweller", "The Dweller", "unlocked", 2, 77.0),
    (300401, "hero-ferrari", "Hero Ferrari", "unlocked", 3, 10.0),
    (300402, "jude-navarro", "Jude Navarro", "unlocked", 2, 20.0),
    (300403, "wellington-beck", "Wellington Beck", "known", 0, 0.0),
    (300404, "kit-fowler", "Kit Fowler", "known", 0, 0.0),
    (300405, "uma-laszlo", "Uma Laszlo", "known", 0, 0.0),
    (300406, "domino-green", "Domino Green", "known", 0, 0.0),
]


def insert_golden_snapshot() -> int:
    with db.connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO commander_snapshots(
                captured_at, source, journal_dir, materials_at, engineers_at,
                loadout_at, active_ship_type, active_ship_ident, active_ship_name
            ) VALUES (?, 'journals', ?, ?, ?, ?, 'krait_mkii', 'TA-27K',
                      'Krait mk ii ingenieriz')
            """,
            (
                "2026-12-29T21:05:00Z",
                "C:\\Users\\DeadW\\Saved Games\\Frontier Developments\\Elite Dangerous",
                "2026-12-29T18:58:21Z",
                "2026-12-29T18:58:23Z",
                "2026-12-29T20:54:55Z",
            ),
        )
        snapshot_id = int(cursor.lastrowid)
        conn.executemany(
            """
            INSERT INTO commander_materials(snapshot_id, material_key, category, count)
            VALUES (?, ?, ?, ?)
            """,
            [
                (snapshot_id, key, category, count)
                for key, category, count in GOLDEN_MATERIALS
            ],
        )
        conn.executemany(
            """
            INSERT INTO commander_engineers(
                snapshot_id, ed_id, engineer_id, engineer_name, status, rank,
                rank_progress, raw_progress
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    snapshot_id,
                    ed_id,
                    engineer_id,
                    name,
                    status,
                    rank,
                    progress,
                    status.capitalize(),
                )
                for ed_id, engineer_id, name, status, rank, progress in GOLDEN_ENGINEERS
            ],
        )
        conn.commit()
    return snapshot_id


def import_golden_build(client: TestClient) -> dict[str, Any]:
    response = client.post(
        "/api/builds/import",
        json={
            "name": "Krait mk ii ingenieriz",
            "source_format": "edsy_url",
            "payload": _edsy_url(_golden_loadout()),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["build"]


def test_plan_golden_ta27k(client: TestClient) -> None:
    import_golden_build(client)
    snapshot_id = insert_golden_snapshot()

    response = client.get("/api/builds/1/plan")
    assert response.status_code == 200, response.text
    plan = response.json()

    assert plan["build_id"] == 1
    assert plan["build_name"] == "Krait mk ii ingenieriz"
    assert plan["assumptions"] == {
        "roll_model": "rank5",
        "rolls_by_grade": {"1": 1, "2": 2, "3": 3, "4": 4, "5": 5},
        "include_colonia": False,
        "from_grade": 1,
        "use_loadout": False,
        "loadout_status": "disabled",
        "loadout_at": "2026-12-29T20:54:55Z",
        "snapshot_id": snapshot_id,
        "materials_at": "2026-12-29T18:58:21Z",
        "engineers_at": "2026-12-29T18:58:23Z",
    }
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
    assert plan["unmatched"] == []
    assert plan["unlock_order"] == [
        "liz-ryder",
        "hera-tani",
        "broo-tarquin",
        "selene-jean",
        "didi-vatermann",
        "lei-cheung",
        "ram-tah",
    ]

    modules = plan["modules"]
    assert len(modules) == 9
    assert [module["index"] for module in modules] == list(range(9))
    assert [module["engineer"]["id"] for module in modules] == [
        "tod-mcquinn",
        "tod-mcquinn",
        "tod-mcquinn",
        "broo-tarquin",
        "broo-tarquin",
        "didi-vatermann",
        "didi-vatermann",
        "ram-tah",
        "ram-tah",
    ]

    first = modules[0]
    assert first == {
        "index": 0,
        "slot": "LargeHardpoint1",
        "item_symbol": "hpt_multicannon_fixed_large",
        "module_type": "Multi-cannon",
        "display_name": "Multi-cannon 3C/F",
        "blueprint": {
            "id": "multi-cannon-overcharged-weapon",
            "name": "Overcharged Weapon",
            "max_grade": 5,
        },
        "target_grade": 5,
        "current_grade": 0,
        "experimental": {"id": "multi-cannon-auto-loader", "name": "Auto Loader"},
        "experimental_already_applied": False,
        "satisfied": False,
        "engineer": {
            "id": "tod-mcquinn",
            "name": 'Tod "The Blaster" McQuinn',
            "region": "bubble",
            "status": "unlocked",
            "rank_current": 3,
            "rank_required": 5,
            "rank_ok": False,
            "status_ok": True,
        },
        "alternatives": [
            {
                "id": "marsha-hicks",
                "name": "Marsha Hicks",
                "region": "colonia",
                "status": "unknown",
                "rank_current": None,
            }
        ],
        "rolls": [
            {
                "grade": 1,
                "rolls": 1,
                "ingredients": [{"key": "nickel", "quantity": 1}],
            },
            {
                "grade": 2,
                "rolls": 2,
                "ingredients": [
                    {"key": "conductivecomponents", "quantity": 2},
                    {"key": "nickel", "quantity": 2},
                ],
            },
            {
                "grade": 3,
                "rolls": 3,
                "ingredients": [
                    {"key": "conductivecomponents", "quantity": 3},
                    {"key": "electrochemicalarrays", "quantity": 3},
                    {"key": "nickel", "quantity": 3},
                ],
            },
            {
                "grade": 4,
                "rolls": 4,
                "ingredients": [
                    {"key": "conductiveceramics", "quantity": 4},
                    {"key": "polymercapacitors", "quantity": 4},
                    {"key": "zinc", "quantity": 4},
                ],
            },
            {
                "grade": 5,
                "rolls": 5,
                "ingredients": [
                    {"key": "conductivepolymers", "quantity": 5},
                    {"key": "modifiedembeddedfirmware", "quantity": 5},
                    {"key": "zirconium", "quantity": 5},
                ],
            },
        ],
        "materials": [
            {"key": "conductiveceramics", "quantity": 4},
            {"key": "conductivecomponents", "quantity": 5},
            {"key": "conductivepolymers", "quantity": 5},
            {"key": "electrochemicalarrays", "quantity": 3},
            {"key": "highdensitycomposites", "quantity": 3},
            {"key": "mechanicalcomponents", "quantity": 3},
            {"key": "mechanicalequipment", "quantity": 4},
            {"key": "modifiedembeddedfirmware", "quantity": 5},
            {"key": "nickel", "quantity": 6},
            {"key": "polymercapacitors", "quantity": 4},
            {"key": "zinc", "quantity": 4},
            {"key": "zirconium", "quantity": 5},
        ],
        "warnings": [],
    }
    assert modules[2]["experimental"] == {
        "id": "multi-cannon-corrosive-shell",
        "name": "Corrosive Shell",
    }
    assert modules[7]["target_grade"] == 1
    assert modules[7]["engineer"]["rank_required"] == 1
    assert modules[8]["target_grade"] == 5

    engineers = {engineer["id"]: engineer for engineer in plan["engineers"]}
    assert len(plan["engineers"]) == 9
    assert [engineer["id"] for engineer in plan["engineers"]] == sorted(engineers)
    assert engineers["broo-tarquin"]["region"] == "bubble"
    assert engineers["broo-tarquin"]["status"] == "unknown"
    assert engineers["broo-tarquin"]["rank_current"] is None
    assert engineers["broo-tarquin"]["rank_required"] == 5
    assert engineers["broo-tarquin"]["rank_ok"] is False
    assert engineers["broo-tarquin"]["referral_ready"] is None
    assert engineers["broo-tarquin"]["required_for"] == [
        "beam-laser-efficient-weapon"
    ]
    assert engineers["broo-tarquin"]["unlock_chain"] == [
        "liz-ryder",
        "hera-tani",
        "broo-tarquin",
    ]
    broo_steps = engineers["broo-tarquin"]["steps"]
    assert broo_steps[0]["kind"] == "referral"
    assert broo_steps[0]["referrer_id"] == "hera-tani"
    assert broo_steps[0]["status"] == "pending"
    assert broo_steps[1]["kind"] == "activity_rank"
    assert broo_steps[1]["status"] == "manual_check"
    assert broo_steps[2]["kind"] == "commodity"
    assert broo_steps[2]["quantity"] == 50
    assert broo_steps[2]["have"] is None
    assert broo_steps[2]["missing"] is None
    assert broo_steps[2]["status"] == "manual_check"
    assert broo_steps[3]["kind"] == "engineer_rank"
    assert broo_steps[3]["rank_current"] is None
    assert broo_steps[3]["rank_required"] == 5
    assert broo_steps[3]["status"] == "pending"

    tod = engineers["tod-mcquinn"]
    assert tod["status"] == "unlocked"
    assert tod["rank_current"] == 3
    assert tod["rank_progress"] == 2.0
    assert tod["rank_required"] == 5
    assert tod["rank_ok"] is False
    assert tod["referral_ready"] is False
    assert tod["required_for"] == [
        "multi-cannon-overcharged-weapon",
        "referral:selene-jean",
    ]
    assert tod["unlock_chain"] == ["tod-mcquinn"]
    tod_rank_steps = [step for step in tod["steps"] if step["kind"] == "engineer_rank"]
    assert len(tod_rank_steps) == 1
    assert tod_rank_steps[0]["rank_current"] == 3
    assert tod_rank_steps[0]["rank_required"] == 5
    assert tod_rank_steps[0]["status"] == "pending"

    dweller = engineers["the-dweller"]
    assert dweller["status"] == "unlocked"
    assert dweller["rank_current"] == 2
    assert dweller["rank_progress"] == 77.0
    assert dweller["rank_required"] is None
    assert dweller["rank_ok"] is False
    assert dweller["referral_ready"] is False
    assert dweller["required_for"] == ["referral:lei-cheung"]
    assert dweller["unlock_chain"] == ["the-dweller"]
    assert [step["kind"] for step in dweller["steps"]] == ["engineer_rank"]
    assert dweller["steps"][0]["rank_current"] == 2
    assert dweller["steps"][0]["rank_required"] == 3
    assert dweller["steps"][0]["rank_progress_required"] == 33.34
    assert dweller["steps"][0]["status"] == "pending"

    ram = engineers["ram-tah"]
    assert ram["unlock_chain"] == ["the-dweller", "lei-cheung", "ram-tah"]
    assert ram["required_for"] == [
        "heat-sink-launcher-ammo-capacity",
        "point-defence-lightweight",
    ]
    ram_material_steps = [
        step for step in ram["steps"] if step["kind"] == "material_item"
    ]
    assert len(ram_material_steps) == 1
    assert ram_material_steps[0]["item_key"] == "scandatabanks"
    assert ram_material_steps[0]["quantity"] == 50
    assert ram_material_steps[0]["have"] == 12
    assert ram_material_steps[0]["missing"] == 38
    assert ram_material_steps[0]["status"] == "missing"

    materials = plan["materials"]
    assert len(materials["totals"]) == 41
    assert len(materials["covered"]) == 8
    assert materials["by_kind"] == {
        "raw": {
            "types_needed": 12,
            "types_missing": 12,
            "quantity_needed": 110,
            "quantity_missing": 104,
        },
        "manufactured": {
            "types_needed": 24,
            "types_missing": 17,
            "quantity_needed": 250,
            "quantity_missing": 175,
        },
        "encoded": {
            "types_needed": 5,
            "types_missing": 4,
            "quantity_needed": 45,
            "quantity_missing": 33,
        },
    }
    totals = {item["key"]: item for item in materials["totals"]}
    assert totals["modifiedembeddedfirmware"]["needed"] == 15
    assert totals["modifiedembeddedfirmware"]["have"] == 0
    assert totals["modifiedembeddedfirmware"]["missing"] == 15
    assert totals["imperialshielding"]["needed"] == 10
    assert totals["imperialshielding"]["missing"] == 10
    assert totals["zirconium"]["needed"] == 15
    assert totals["zirconium"]["missing"] == 15
    assert totals["conductiveceramics"]["needed"] == 38
    assert totals["conductiveceramics"]["have"] == 6
    assert totals["conductiveceramics"]["missing"] == 32
    assert totals["nickel"]["needed"] == 18
    assert totals["nickel"]["have"] == 6
    assert totals["nickel"]["missing"] == 12
    covered = {item["key"] for item in materials["covered"]}
    assert covered == {
        "shielddensityreports",
        "focuscrystals",
        "heatdispersionplate",
        "highdensitycomposites",
        "mechanicalcomponents",
        "phasealloys",
        "protolightalloys",
        "salvagedalloys",
    }
    assert all(item["covered"] for item in materials["covered"])
    assert all(not item["covered"] for item in materials["totals"] if item["missing"] > 0)

    unlock_materials = plan["unlock_materials"]
    assert unlock_materials["totals"] == [
        {
            "key": "scandatabanks",
            "display_name": "Classified Scan Databanks",
            "display_name_en": "Classified Scan Databanks",
            "kind": "encoded",
            "group": "DataArchives",
            "rarity": "Standard",
            "origin_notes": (
                "Ship scanning (transport ships); Surface POI; "
                "Needed for Ram Tah (50)"
            ),
            "needed": 50,
            "have": 12,
            "missing": 38,
            "covered": False,
            "engineers": ["ram-tah"],
        }
    ]
    commodities = unlock_materials["commodities"]
    assert [
        (item["name"], item["quantity"], item["engineers"], item["status"])
        for item in commodities
    ] == [
        ("Landmines", 200, ["liz-ryder"], "manual_check"),
        ("Kamitra Cigars", 50, ["hera-tani"], "manual_check"),
        ("Fujin Tea", 50, ["broo-tarquin"], "manual_check"),
        ("Painite", 10, ["selene-jean"], "manual_check"),
        ("Lavian Brandy", 50, ["didi-vatermann"], "manual_check"),
        ("Gold", 200, ["lei-cheung"], "manual_check"),
    ]
    assert all(
        item["have"] is None and item["missing"] is None for item in commodities
    )
    painite = next(item for item in commodities if item["name"] == "Painite")
    assert painite["note"] == "Debe ser minado (no comprado)"


def test_plan_is_deterministic(client: TestClient) -> None:
    import_golden_build(client)
    insert_golden_snapshot()

    first = client.get("/api/builds/1/plan").json()
    second = client.get("/api/builds/1/plan").json()
    first.pop("generated_at")
    second.pop("generated_at")
    assert first == second


def test_plan_build_not_found(client: TestClient) -> None:
    insert_golden_snapshot()
    response = client.get("/api/builds/99/plan")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "BUILD_NOT_FOUND"
    assert error["details"] == {"id": 99}


def test_plan_no_commander_state(client: TestClient) -> None:
    import_golden_build(client)
    response = client.get("/api/builds/1/plan")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "NO_COMMANDER_STATE"
    assert error["message"] == "Primero actualiza el estado del comandante"


def test_plan_colonia_excluded_by_default_and_allowed_with_query(
    client: TestClient,
) -> None:
    payload = {
        "event": "Loadout",
        "Ship": "krait_mkii",
        "ShipIdent": "TA-27K",
        "ShipName": "Colonia test",
        "Modules": [
            {
                "Slot": "MediumHardpoint1",
                "Item": "hpt_beamlaser_fixed_medium",
                "Engineering": {
                    "BlueprintName": "Weapon_Efficient",
                    "Level": 5,
                    "ExperimentalEffect": "special_beamlaser_thermalvent",
                    "Engineer": "Mel Brandon",
                    "EngineerID": 300280,
                },
            }
        ],
    }
    response = client.post(
        "/api/builds/import",
        json={
            "name": "Colonia test",
            "source_format": "journal_loadout",
            "payload": payload,
        },
    )
    assert response.status_code == 201, response.text
    insert_golden_snapshot()

    default_plan = client.get("/api/builds/1/plan").json()
    assert default_plan["assumptions"]["include_colonia"] is False
    module = default_plan["modules"][0]
    assert module["engineer"]["id"] == "broo-tarquin"
    assert "broo-tarquin" not in [item["id"] for item in module["alternatives"]]
    assert "mel-brandon" in [item["id"] for item in module["alternatives"]]
    assert any("mel-brandon" in warning for warning in module["warnings"])
    assert default_plan["warnings"]

    colonia_plan = client.get(
        "/api/builds/1/plan?include_colonia=true"
    ).json()
    assert colonia_plan["assumptions"]["include_colonia"] is True
    module = colonia_plan["modules"][0]
    assert module["engineer"]["id"] == "mel-brandon"
    assert module["engineer"]["region"] == "colonia"
    assert [item["id"] for item in module["alternatives"]] == ["broo-tarquin"]
    assert colonia_plan["unlock_order"]
    assert colonia_plan["summary"]["engineers_required"] == 1


def test_plan_updates_when_rank_and_inventory_change(client: TestClient) -> None:
    import_golden_build(client)
    snapshot_id = insert_golden_snapshot()
    baseline = client.get("/api/builds/1/plan").json()
    needed_items = [
        (item["key"], item["kind"]) for item in baseline["materials"]["totals"]
    ]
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
        conn.executemany(
            """
            INSERT INTO commander_materials(snapshot_id, material_key, category, count)
            VALUES (?, ?, ?, 1000)
            ON CONFLICT(snapshot_id, material_key) DO UPDATE SET count = 1000
            """,
            [
                (snapshot_id, key, kind) for key, kind in needed_items
            ]
            + [(snapshot_id, "scandatabanks", "encoded")],
        )
        conn.commit()

    plan = client.get("/api/builds/1/plan").json()
    assert plan["summary"]["engineers_rank_insufficient"] == 0
    assert plan["summary"]["materials"] == {
        "types_needed": 41,
        "types_missing": 0,
        "covered": 41,
    }
    assert plan["summary"]["unlock_materials_missing"] == 0
    assert plan["unlock_materials"]["totals"][0]["have"] == 1000
    assert plan["unlock_materials"]["totals"][0]["missing"] == 0
    assert plan["unlock_materials"]["totals"][0]["covered"] is True
    engineers = {item["id"]: item for item in plan["engineers"]}
    assert engineers["tod-mcquinn"]["rank_ok"] is True
    assert engineers["tod-mcquinn"]["referral_ready"] is True
    assert engineers["tod-mcquinn"]["steps"] == []
    assert engineers["the-dweller"]["referral_ready"] is True
    assert engineers["the-dweller"]["steps"] == []
    selene = engineers["selene-jean"]
    referral_step = next(
        step for step in selene["steps"] if step["kind"] == "referral"
    )
    assert referral_step["referrer_status"] == "unlocked"
    assert referral_step["status"] == "ok"


def test_plan_unmatched_and_invalid_experimental(client: TestClient) -> None:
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
                    "blueprint": "Overcharged",
                    "grade": 5,
                    "experimental": "Mystery Effect",
                },
            },
        ],
    }
    response = client.post(
        "/api/builds/import",
        json={"name": "Parcial", "source_format": "normalized", "payload": payload},
    )
    assert response.status_code == 201, response.text
    insert_golden_snapshot()

    plan = client.get("/api/builds/1/plan").json()
    assert len(plan["modules"]) == 1
    module = plan["modules"][0]
    assert module["slot"] == "Slot2"
    assert module["index"] == 0
    assert module["experimental"] is None
    assert module["warnings"]
    # Sin experimental, los materiales son solo los del blueprint.
    assert all(
        item["key"] != "mechanicalequipment" for item in module["materials"]
    )
    reasons = {(item["slot"], item["reason"]) for item in plan["unmatched"]}
    assert ("Slot1", "unknown_module") in reasons
    assert ("Slot2", "unknown_experimental") in reasons
    assert plan["warnings"]
    assert plan["summary"]["engineered_modules"] == 1
