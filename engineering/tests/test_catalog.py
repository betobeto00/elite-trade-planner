from __future__ import annotations

import copy
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from app import catalog_loader, db
from app.catalog_loader import (
    CatalogLoadError,
    CatalogRefreshConflict,
    apply_seed,
    load_seed,
)
from app.scripts import refresh_catalog


def test_seed_integrity_counts_and_classification() -> None:
    seed = load_seed()

    assert len(seed.materials) == 339
    assert Counter(row["kind"] for row in seed.materials) == {
        "raw": 28,
        "manufactured": 147,
        "encoded": 164,
    }
    assert len(seed.material_aliases) == 339
    non_identity = {
        row["alias_key"]: row["material_key"]
        for row in seed.material_aliases
        if row["alias_key"] != row["material_key"]
    }
    assert len(non_identity) == 10
    assert non_identity["aberrantshieldpatternanalysis"] == "shieldpatternanalysis"
    assert non_identity["strangewakesolutions"] == "wakesolutions"
    assert non_identity["peculiarshieldfrequencydata"] == "shieldfrequencydata"

    assert len(seed.blueprints) == 194
    assert len(seed.blueprint_grades) == 820
    assert len(seed.experimentals) == 154
    assert len(seed.blueprint_engineers) == 609
    assert len(seed.experimental_engineers) == 510
    assert len(seed.blueprint_ingredients) == 2044
    assert len(seed.experimental_ingredients) == 508
    used = {row["material_key"] for row in seed.blueprint_ingredients} | {
        row["material_key"] for row in seed.experimental_ingredients
    }
    assert len(used) == 177
    assert used <= seed.material_keys

    blueprint_ids = [row["id"] for row in seed.blueprints]
    experimental_ids = [row["id"] for row in seed.experimentals]
    assert len(set(blueprint_ids)) == len(blueprint_ids)
    assert len(set(experimental_ids)) == len(experimental_ids)
    assert not (set(blueprint_ids) & set(experimental_ids))
    assert "multi-cannon-overcharged-weapon" in blueprint_ids
    assert "multi-cannon-auto-loader" in experimental_ids

    assert len(seed.engineers) == 34
    assert len(seed.engineer_requirements) == 63
    assert len(seed.engineer_referrals) == 20
    assert seed.warnings == []
    assert len(seed.module_mappings) == 937
    catalog_types = {row["module_type"] for row in seed.blueprints} | {
        row["module_type"] for row in seed.experimentals
    }
    assert len(catalog_types) == 40
    assert catalog_types <= {row["module_type"] for row in seed.module_mappings}
    assert len(seed.catalog_sha256) == 64


def test_journal_aliases_resolve_observed_loadout(client: TestClient) -> None:
    with db.connection() as conn:
        mappings = {
            row["item_symbol"]: row["module_type"]
            for row in conn.execute(
                "SELECT item_symbol, module_type FROM module_mappings"
            ).fetchall()
        }
        blueprint_aliases = {
            (row["module_type"], row["alias_key"]): row["blueprint_id"]
            for row in conn.execute(
                "SELECT module_type, alias_key, blueprint_id FROM blueprint_aliases"
            ).fetchall()
        }
        experimental_aliases = {
            (row["module_type"], row["alias_key"]): row["experimental_id"]
            for row in conn.execute(
                "SELECT module_type, alias_key, experimental_id FROM experimental_aliases"
            ).fetchall()
        }

    expected_modules = {
        "hpt_multicannon_gimbal_large": "Multi-cannon",
        "hpt_pulselaserburst_gimbal_large": "Burst Laser",
        "hpt_shieldbooster_size0_class5": "Shield Booster",
        "int_hyperdrive_overcharge_size5_class5": "Frame Shift Drive",
        "int_powerdistributor_size6_class5": "Power Distributor",
        "int_shieldgenerator_size6_class2": "Shield Generator",
        "int_detailedsurfacescanner_tiny": "Surface Scanner",
    }
    for symbol, module_type in expected_modules.items():
        assert mappings[symbol] == module_type

    expected_blueprints = {
        ("Multi-cannon", "weapon-efficient"): "multi-cannon-efficient-weapon",
        ("Burst Laser", "weapon-focused"): "burst-laser-focused-weapon",
        ("Shield Booster", "shieldbooster-thermic"): "shield-booster-thermal-resistant",
        ("Frame Shift Drive", "fsd-longrange"): "frame-shift-drive-increased-fsd-range",
        ("Power Distributor", "powerdistributor-highfrequency"): (
            "power-distributor-high-charge-capacity"
        ),
        ("Shield Generator", "shieldgenerator-kinetic"): (
            "shield-generator-kinetic-resistant-shields"
        ),
        ("Surface Scanner", "sensor-expanded"): (
            "surface-scanner-expanded-probe-scanning-radius"
        ),
    }
    for key, blueprint_id in expected_blueprints.items():
        assert blueprint_aliases[key] == blueprint_id
    assert experimental_aliases[("Frame Shift Drive", "special-fsd-heavy")] == (
        "frame-shift-drive-deep-charge"
    )


def test_catalog_status_and_materials_endpoints(client: TestClient) -> None:
    status_response = client.get("/api/catalog/status")
    assert status_response.status_code == 200
    status = status_response.json()
    assert status["counts"] == {
        "materials": 339,
        "blueprints": 194,
        "blueprint_grades": 820,
        "experimentals": 154,
        "engineers": 34,
        "module_mappings": 937,
    }
    assert status["warnings"] == []
    assert status["catalog_version"] == "2026-12-29"
    assert len(status["catalog_sha256"]) == 64
    assert status["sources"][0]["source"] == "edengineer"
    assert status["sources"][0]["version"].startswith("2cadd66d1950")
    for source in status["sources"]:
        assert set(source) == {"source", "version", "sha256", "imported_at"}
        assert len(source["sha256"]) == 64

    materials_response = client.get("/api/materials")
    assert materials_response.status_code == 200
    materials = materials_response.json()["materials"]
    assert len(materials) == 339
    assert Counter(row["kind"] for row in materials) == {
        "raw": 28,
        "manufactured": 147,
        "encoded": 164,
    }
    sample = next(row for row in materials if row["key"] == "scandatabanks")
    assert sample == {
        "key": "scandatabanks",
        "display_name": "Classified Scan Databanks",
        "display_name_en": "Classified Scan Databanks",
        "kind": "encoded",
        "group": sample["group"],
        "rarity": sample["rarity"],
        "origin_notes": (
            "Ship scanning (transport ships); Surface POI; Needed for Ram Tah (50)"
        ),
    }


def test_engineers_list_detail_and_snapshot_inventory(client: TestClient) -> None:
    listing = client.get("/api/engineers")
    assert listing.status_code == 200
    engineers = listing.json()["engineers"]
    assert len(engineers) == 34
    ram = next(row for row in engineers if row["id"] == "ram-tah")
    assert ram["status"] == "unknown"
    assert ram["rank"] is None
    assert ram["rank_progress"] is None
    assert ram["referral_ready"] is None
    assert ram["max_grade_offered"] == 5
    tod = next(row for row in engineers if row["id"] == "tod-mcquinn")
    assert tod["name"] == 'Tod "The Blaster" McQuinn'

    detail_response = client.get("/api/engineers/ram-tah")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["engineer"]["system"] == "Meene"
    assert detail["engineer"]["station"] == "Phoenix Base"
    assert detail["referral"] == {
        "referrer_id": "lei-cheung",
        "rank_required": 3,
        "rank_progress_required": 33.34,
    }
    material_req = next(
        row for row in detail["requirements"] if row["kind"] == "material_item"
    )
    assert material_req["item_key"] == "scandatabanks"
    assert material_req["quantity"] == 50
    assert material_req["have"] is None
    assert material_req["missing"] is None
    assert len(detail["blueprints"]) >= 1

    with db.connection() as conn:
        cursor = conn.execute(
            "INSERT INTO commander_snapshots(captured_at, source) VALUES (?, ?)",
            ("2026-12-29T20:00:00Z", "journals"),
        )
        snapshot_id = cursor.lastrowid
        conn.execute(
            """
            INSERT INTO commander_materials(snapshot_id, material_key, category, count)
            VALUES (?, 'scandatabanks', 'encoded', 12)
            """,
            (snapshot_id,),
        )
        conn.execute(
            """
            INSERT INTO commander_engineers
                (snapshot_id, ed_id, engineer_id, engineer_name, status, rank, rank_progress)
            VALUES (?, 300260, 'tod-mcquinn', 'Tod "The Blaster" McQuinn', 'unlocked', 3, 2.0)
            """,
            (snapshot_id,),
        )
        conn.execute(
            """
            INSERT INTO commander_engineers
                (snapshot_id, ed_id, engineer_id, engineer_name, status, rank, rank_progress)
            VALUES (?, 300110, NULL, 'Ram Tah', 'unlocked', 5, 0.0)
            """,
            (snapshot_id,),
        )
        conn.commit()

    detail = client.get("/api/engineers/ram-tah").json()
    material_req = next(
        row for row in detail["requirements"] if row["kind"] == "material_item"
    )
    assert material_req["have"] == 12
    assert material_req["missing"] == 38
    assert detail["status"]["status"] == "unlocked"
    assert detail["status"]["rank"] == 5
    assert detail["status"]["referral_ready"] is True

    engineers = client.get("/api/engineers").json()["engineers"]
    tod = next(row for row in engineers if row["id"] == "tod-mcquinn")
    assert tod["status"] == "unlocked"
    assert tod["rank"] == 3
    assert tod["rank_progress"] == 2.0
    assert tod["referral_ready"] is False

    missing = client.get("/api/engineers/no-such-engineer")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "ENGINEER_NOT_FOUND"


def test_catalog_refresh_endpoint_and_body_validation(client: TestClient) -> None:
    for payload in ({}, {"source": "bundled"}):
        response = client.post("/api/catalog/refresh", json=payload)
        assert response.status_code == 200
        body = response.json()
        assert body["reloaded"] is True
        assert body["counts"]["blueprints"] == 194
        assert body["counts"]["experimentals"] == 154

    invalid = client.post("/api/catalog/refresh", json={"source": "remote"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
    extra = client.post("/api/catalog/refresh", json={"unexpected": True})
    assert extra.status_code == 422


def test_catalog_refresh_conflict_aborts_without_changes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with db.connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO builds(name, source_format, created_at, updated_at)
            VALUES ('Golden', 'normalized', '2026-12-29T00:00:00Z', '2026-12-29T00:00:00Z')
            """
        )
        build_id = cursor.lastrowid
        conn.execute(
            """
            INSERT INTO build_modules(build_id, item_symbol, blueprint_id, target_grade)
            VALUES (?, 'hpt_multicannon_gimbal_large', 'multi-cannon-overcharged-weapon', 5)
            """,
            (build_id,),
        )
        conn.commit()

    bad_seed = copy.deepcopy(load_seed())
    bad_seed.blueprints = [
        row
        for row in bad_seed.blueprints
        if row["id"] != "multi-cannon-overcharged-weapon"
    ]
    monkeypatch.setattr(catalog_loader, "load_seed", lambda data_dir=None: bad_seed)

    response = client.post("/api/catalog/refresh", json={})
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "CATALOG_REFRESH_CONFLICT"
    assert "multi-cannon-overcharged-weapon" in error["details"]["missing_ids"]

    status = client.get("/api/catalog/status").json()
    assert status["counts"]["blueprints"] == 194
    with db.connection() as conn:
        row = conn.execute(
            "SELECT blueprint_id FROM build_modules WHERE build_id = ?", (build_id,)
        ).fetchone()
        assert row["blueprint_id"] == "multi-cannon-overcharged-weapon"


def test_apply_seed_conflict_includes_plan_runs(client: TestClient) -> None:
    seed = load_seed()
    bad_seed = copy.deepcopy(seed)
    bad_seed.experimentals = [
        row for row in bad_seed.experimentals if row["id"] != "multi-cannon-auto-loader"
    ]
    with db.connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO builds(name, source_format, created_at, updated_at)
            VALUES ('Plan', 'normalized', '2026-12-29T00:00:00Z', '2026-12-29T00:00:00Z')
            """
        )
        build_id = cursor.lastrowid
        conn.execute(
            """
            INSERT INTO plan_runs
                (build_id, options_json, assumptions_json, result_json, created_at)
            VALUES (
                ?, '{}', '{}',
                '{"modules":[{"experimental_id":"multi-cannon-auto-loader"}]}',
                '2026-12-29T00:00:00Z'
            )
            """,
            (build_id,),
        )
        conn.commit()
        with pytest.raises(CatalogRefreshConflict) as exc_info:
            with conn:
                apply_seed(conn, bad_seed)
    assert exc_info.value.missing_ids == ["multi-cannon-auto-loader"]


def test_refresh_catalog_invalid_seed_returns_controlled_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(data_dir=None):
        raise CatalogLoadError("missing_seed_file:blueprints.json")

    monkeypatch.setattr(catalog_loader, "load_seed", broken)
    response = client.post("/api/catalog/refresh", json={})
    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "CATALOG_REFRESH_FAILED"
    assert error["details"]["reason"] == "missing_seed_file:blueprints.json"


def test_refresh_catalog_script_reloads_bundled_seed(client: TestClient) -> None:
    assert refresh_catalog.main(["--data-dir", str(catalog_loader.DEFAULT_DATA_DIR)]) == 0
    status = client.get("/api/catalog/status").json()
    assert status["counts"]["materials"] == 339
