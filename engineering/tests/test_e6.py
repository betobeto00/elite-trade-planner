from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from test_commander import _materials_event, _write_journal
from test_plan import GOLDEN_MATERIALS, import_golden_build

from app import db
from app.config import DEFAULT_HOST

FIXTURES = Path(__file__).resolve().parent / "fixtures"
FIXTURE_JOURNAL = FIXTURES / "journals" / "Journal.2026-12-29T18.58.21.01.log"
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_REQUEST_BYTES = 8 * 1024 * 1024


def test_snapshot_retention_keeps_last_20_and_cascades(client: TestClient) -> None:
    payload = {
        "materials": _materials_event(
            "2026-12-29T18:58:21Z", [("nickel", "raw", 1)]
        )
    }
    first = client.post("/api/commander/import", json=payload)
    assert first.status_code == 201, first.text
    assert first.json()["snapshot"]["id"] == 1

    with db.connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO builds(
                name, source_format, created_at, updated_at
            ) VALUES ('Retención', 'normalized', '2026-12-29T19:00:00Z',
                      '2026-12-29T19:00:00Z')
            """
        )
        build_id = int(cursor.lastrowid)
        conn.execute(
            """
            INSERT INTO plan_runs(
                build_id, snapshot_id, options_json, assumptions_json,
                result_json, created_at
            ) VALUES (?, 1, '{}', '{}', '{}', '2026-12-29T19:00:00Z')
            """,
            (build_id,),
        )
        conn.commit()

    for expected_id in range(2, 22):
        response = client.post(
            "/api/commander/import",
            json={
                "materials": _materials_event(
                    "2026-12-29T18:58:21Z", [("nickel", "raw", expected_id)]
                )
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["snapshot"]["id"] == expected_id

    with db.connection() as conn:
        snapshot_ids = [
            int(row["id"])
            for row in conn.execute(
                "SELECT id FROM commander_snapshots ORDER BY id"
            ).fetchall()
        ]
        assert snapshot_ids == list(range(2, 22))
        materials_count = conn.execute(
            "SELECT COUNT(*) FROM commander_materials"
        ).fetchone()[0]
        assert materials_count == 20
        old_materials = conn.execute(
            "SELECT COUNT(*) FROM commander_materials WHERE snapshot_id < 2"
        ).fetchone()[0]
        assert old_materials == 0
        engineers_count = conn.execute(
            "SELECT COUNT(*) FROM commander_engineers"
        ).fetchone()[0]
        assert engineers_count == 0
        plan_run = conn.execute(
            "SELECT snapshot_id FROM plan_runs WHERE build_id = ?", (build_id,)
        ).fetchone()
        assert plan_run is not None and plan_run["snapshot_id"] is None

    state = client.get("/api/commander/state").json()["snapshot"]
    assert state["id"] == 21
    materials = client.get("/api/commander/materials").json()
    assert materials["snapshot_id"] == 21
    assert materials["materials"][0]["count"] == 21


def test_commander_import_limits_and_strict_validation(client: TestClient) -> None:
    oversized_payload = {
        "materials": _materials_event(
            "2026-12-29T18:58:21Z",
            [("nickel", "raw", 1)],
        )
    }
    oversized_payload["materials"]["Raw"][0]["Extra"] = "x" * (MAX_IMPORT_BYTES + 100)
    too_large = client.post("/api/commander/import", json=oversized_payload)
    assert too_large.status_code == 413
    assert too_large.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert too_large.json()["error"]["details"] == {"max_bytes": MAX_IMPORT_BYTES}

    huge_body = client.post(
        "/api/commander/import",
        content=b"{" + b" " * (MAX_REQUEST_BYTES + 10) + b"}",
        headers={"content-type": "application/json"},
    )
    assert huge_body.status_code == 413
    assert huge_body.json() == {
        "error": {
            "code": "PAYLOAD_TOO_LARGE",
            "message": "El cuerpo de la solicitud es demasiado grande",
            "details": {},
        }
    }

    extra_build = client.post(
        "/api/builds/import",
        json={"source_format": "normalized", "payload": {}, "extra": True},
    )
    assert extra_build.status_code == 422
    assert extra_build.json()["error"]["code"] == "VALIDATION_ERROR"

    extra_refresh = client.post(
        "/api/commander/refresh", json={"journal_dir": None, "extra": True}
    )
    assert extra_refresh.status_code == 422
    assert extra_refresh.json()["error"]["code"] == "VALIDATION_ERROR"

    missing_format = client.post("/api/builds/import", json={"payload": {}})
    assert missing_format.status_code == 422
    assert set(missing_format.json()["error"]) == {"code", "message", "details"}

    assert DEFAULT_HOST == "127.0.0.1"


def test_diagnostics_records_last_journal_error_and_redacts_logs(
    client: TestClient, runtime_home: Path, tmp_path: Path
) -> None:
    assert client.get("/api/diagnostics").json()["journals"]["last_error"] is None

    missing_dir = tmp_path / "missing_journals"
    failed = client.post(
        "/api/commander/refresh", json={"journal_dir": str(missing_dir)}
    )
    assert failed.status_code == 400
    diagnostics = client.get("/api/diagnostics").json()
    last_error = diagnostics["journals"]["last_error"]
    assert last_error is not None
    assert set(last_error) == {"code", "message", "at"}
    assert last_error["code"] == "JOURNAL_DIR_NOT_FOUND"
    assert last_error["message"] == "La carpeta de journals no existe"
    assert isinstance(last_error["at"], str) and last_error["at"].endswith("Z")

    secret_material = "supersecretmaterialxyz"
    secret_engineer = "Cmdr Secret Engineer"
    journal_dir = tmp_path / "journals"
    _write_journal(
        journal_dir,
        "Journal.2026-12-29T18.58.21.01.log",
        [
            _materials_event(
                "2026-12-29T18:58:21Z", [(secret_material, "raw", 1)]
            ),
            {
                "event": "EngineerProgress",
                "timestamp": "2026-12-29T18:58:23Z",
                "Engineers": [
                    {
                        "Engineer": secret_engineer,
                        "EngineerID": 999999,
                        "Progress": "Known",
                        "Rank": 1,
                        "RankProgress": 10,
                    }
                ],
            },
        ],
    )
    ok = client.post("/api/commander/refresh", json={"journal_dir": str(journal_dir)})
    assert ok.status_code == 201, ok.text
    assert client.get("/api/diagnostics").json()["journals"]["last_error"] is None

    log_text = (runtime_home / "logs" / "engineering.log").read_text(encoding="utf-8")
    assert secret_material not in log_text
    assert secret_engineer not in log_text
    assert str(journal_dir) not in log_text


def test_anonymous_fixture_is_read_only_and_matches_golden(
    client: TestClient, tmp_path: Path
) -> None:
    fixture_text = FIXTURE_JOURNAL.read_text(encoding="utf-8")
    assert "CMDR" not in fixture_text
    assert '"FID"' not in fixture_text
    assert "Commander" not in fixture_text

    journal_dir = tmp_path / "journals"
    journal_dir.mkdir()
    target = journal_dir / FIXTURE_JOURNAL.name
    shutil.copyfile(FIXTURE_JOURNAL, target)
    before_bytes = target.read_bytes()
    before_mtime = target.stat().st_mtime_ns
    before_files = sorted(path.name for path in journal_dir.iterdir())

    assert (
        client.put("/api/settings", json={"journal_dir": str(journal_dir)}).status_code
        == 200
    )
    response = client.post("/api/commander/refresh", json={})
    assert response.status_code == 201, response.text
    snapshot = response.json()["snapshot"]
    assert snapshot["materials_count"] == 45
    assert snapshot["engineers_count"] == 10
    assert snapshot["materials_at"] == "2026-12-29T18:58:21Z"
    assert snapshot["engineers_at"] == "2026-12-29T18:58:23Z"
    assert snapshot["loadout_at"] == "2026-12-29T20:54:55Z"

    after = target.stat()
    assert target.read_bytes() == before_bytes
    assert after.st_mtime_ns == before_mtime
    assert sorted(path.name for path in journal_dir.iterdir()) == before_files

    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM commander_snapshots").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM commander_materials").fetchone()[0] == 45
        assert conn.execute("SELECT COUNT(*) FROM commander_engineers").fetchone()[0] == 10


def test_golden_fixture_plan_and_performance(client: TestClient, tmp_path: Path) -> None:
    journal_dir = tmp_path / "journals"
    journal_dir.mkdir()
    shutil.copyfile(FIXTURE_JOURNAL, journal_dir / FIXTURE_JOURNAL.name)
    assert (
        client.put("/api/settings", json={"journal_dir": str(journal_dir)}).status_code
        == 200
    )
    refreshed = client.post("/api/commander/refresh", json={})
    assert refreshed.status_code == 201, refreshed.text

    started = time.perf_counter()
    build = import_golden_build(client)
    import_elapsed = time.perf_counter() - started
    assert build["id"] == 1
    assert import_elapsed < 2.0, f"import tardó {import_elapsed:.3f}s"

    timings: list[float] = []
    plan: dict[str, Any] = {}
    for _ in range(3):
        started = time.perf_counter()
        response = client.get("/api/builds/1/plan")
        timings.append(time.perf_counter() - started)
        assert response.status_code == 200, response.text
        plan = response.json()
    assert max(timings) < 0.5, f"plan tardó {max(timings):.3f}s"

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
    assert plan["warnings"] == []
    assert plan["unmatched"] == []

    snapshot = client.get("/api/commander/state").json()["snapshot"]
    assert snapshot["materials_count"] == 45
    assert snapshot["engineers_count"] == 10
    assert snapshot["engineers"] == [
        {
            "engineer_id": row[1],
            "ed_id": row[0],
            "name": row[2],
            "status": row[3],
            "rank": row[4],
            "rank_progress": row[5],
            "raw_progress": row[3].capitalize(),
            "in_catalog": row[1] is not None,
        }
        for row in [
            (300100, "felicity-farseer", "Felicity Farseer", "unlocked", 3, 12.0),
            (300160, "elvira-martuuk", "Elvira Martuuk", "unlocked", 2, 97.0),
            (300180, "the-dweller", "The Dweller", "unlocked", 2, 77.0),
            (300260, "tod-mcquinn", 'Tod "The Blaster" McQuinn', "unlocked", 3, 2.0),
            (300401, "hero-ferrari", "Hero Ferrari", "unlocked", 3, 10.0),
            (300402, "jude-navarro", "Jude Navarro", "unlocked", 2, 20.0),
            (300403, "wellington-beck", "Wellington Beck", "known", 0, 0.0),
            (300404, "kit-fowler", "Kit Fowler", "known", 0, 0.0),
            (300405, "uma-laszlo", "Uma Laszlo", "known", 0, 0.0),
            (300406, "domino-green", "Domino Green", "known", 0, 0.0),
        ]
    ]

    # La fixture y el lector no escriben en journals ni en archivos adyacentes.
    assert sorted(path.name for path in journal_dir.iterdir()) == [
        FIXTURE_JOURNAL.name
    ]
    # El detalle de materiales por categoría sigue el orden y cantidades doradas.
    materials = client.get("/api/commander/materials").json()["materials"]
    by_key = {item["key"]: item for item in materials}
    assert by_key["scandatabanks"]["count"] == 12
    assert by_key["scandatabanks"]["kind"] == "encoded"
    assert len(materials) == len(GOLDEN_MATERIALS)

    # Un error de importación de journal no deja el snapshot corrupto y usa el
    # formato de error uniforme.
    invalid = client.post("/api/commander/import", json={"materials": {}})
    assert invalid.status_code == 422
    assert set(invalid.json()["error"]) == {"code", "message", "details"}
