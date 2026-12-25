"""Tests de seguridad: token 401/202, límites, loopback/Host, CORS y logs redactados."""

from __future__ import annotations

import logging

from fastapi.testclient import TestClient

from app.main import app
from app.security import redact_text


def _event(uid: str = "evt-1", kind: str = "journal", event_type: str = "FSDJump") -> dict:
    return {
        "event_uid": uid,
        "kind": kind,
        "event_type": event_type,
        "event_timestamp": "2026-12-23T12:30:00Z",
        "system": "Rajito",
        "station": None,
        "entry": {"event": event_type, "StarSystem": "Rajito"},
        "state": {"Credits": 9624271},
    }


def _batch(events: list[dict], **extra) -> dict:
    return {
        "batch_id": "batch-1",
        "plugin_version": "0.1.0",
        "commander": "TAJAPERRO",
        "events": events,
        **extra,
    }


def test_ingest_requires_token_401(client, token):
    resp = client.post("/api/ingest/edmc", json=_batch([_event()]))
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHORIZED"
    assert resp.json()["error"]["message"]
    assert token not in resp.text

    resp = client.post(
        "/api/ingest/edmc",
        json=_batch([_event()]),
        headers={"X-Bridge-Token": "0" * 64},
    )
    assert resp.status_code == 401
    assert token not in resp.text


def test_ingest_rejects_duplicate_token_headers(client, token):
    resp = client.post(
        "/api/ingest/edmc",
        json=_batch([_event()]),
        headers=[("X-Bridge-Token", token), ("X-Bridge-Token", token)],
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHORIZED"


def test_ingest_valid_token_returns_202_and_dedupes(client, token):
    events = [_event("evt-1"), _event("evt-2", kind="dashboard", event_type=None)]
    resp = client.post(
        "/api/ingest/edmc",
        json=_batch(events),
        headers={"X-Bridge-Token": token},
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body == {
        "batch_id": "batch-1",
        "accepted": 2,
        "duplicates": 0,
        "rejected": 0,
        "errors": [],
    }
    assert token not in resp.text

    again = client.post(
        "/api/ingest/edmc",
        json=_batch(events),
        headers={"X-Bridge-Token": token},
    )
    assert again.status_code == 202
    assert again.json()["accepted"] == 0
    assert again.json()["duplicates"] == 2

    mixed = client.post(
        "/api/ingest/edmc",
        json=_batch([_event("evt-1"), _event("evt-3")]),
        headers={"X-Bridge-Token": token},
    )
    assert mixed.status_code == 202
    assert mixed.json()["accepted"] == 1
    assert mixed.json()["duplicates"] == 1

    health = client.get("/api/health").json()
    assert health["edmc_bridge"]["connected"] is True
    assert health["edmc_bridge"]["last_event_at"] is not None
    diagnostics = client.get("/api/diagnostics").json()
    assert diagnostics["counts"]["ingest_events"] == 3
    assert diagnostics["ingest"]["total"] == 3


def test_ingest_too_many_events_413(client, token):
    events = [_event(f"evt-{i}") for i in range(201)]
    resp = client.post(
        "/api/ingest/edmc",
        json=_batch(events),
        headers={"X-Bridge-Token": token},
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_ingest_too_large_body_413(client, token):
    resp = client.post(
        "/api/ingest/edmc",
        content=b"x" * (2 * 1024 * 1024 + 1),
        headers={"X-Bridge-Token": token, "Content-Type": "application/json"},
    )
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_ingest_bad_payloads_400(client, token):
    headers = {"X-Bridge-Token": token}
    cases = [
        b"",
        b"{no-json",
        b"[]",
        b'{"events": "no-lista"}',
        b'{"events": [{"event_uid": "x", "kind": "otro"}]}',
        b'{"events": [{"kind": "journal"}]}',
        b'{"events": [{"event_uid": "con espacio", "kind": "journal"}]}',
    ]
    for raw in cases:
        resp = client.post("/api/ingest/edmc", content=raw, headers=headers)
        assert resp.status_code == 400, raw[:50]
        assert resp.json()["error"]["code"] == "INVALID_REQUEST"
        assert token not in resp.text


def test_non_loopback_client_is_rejected(env, token):
    with TestClient(
        app,
        base_url="http://127.0.0.1:8787",
        client=("192.168.1.50", 50000),
    ) as remote:
        resp = remote.get("/api/health")
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "FORBIDDEN"
        resp = remote.post(
            "/api/ingest/edmc", json=_batch([_event()]), headers={"X-Bridge-Token": token}
        )
        assert resp.status_code == 403
        assert token not in resp.text


def test_untrusted_host_header_is_rejected(client, token):
    resp = client.get("/api/health", headers={"host": "evil.example"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "INVALID_HOST"
    resp = client.get("/api/health", headers={"host": "127.0.0.1:8787"})
    assert resp.status_code == 200
    resp = client.get("/api/health", headers={"host": "localhost:8787"})
    assert resp.status_code == 200


def test_cors_only_dev_frontend_origin(client):
    allowed = client.options(
        "/api/health",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"

    denied = client.options(
        "/api/health",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


def test_redact_text_patterns():
    token = "a" * 64
    text = (
        f"X-Bridge-Token: {token} Authorization: Bearer abc.def "
        "token=secreto api_key=xyz ghp_123456789012345678901234"
    )
    redacted = redact_text(text, token)
    assert token not in redacted
    assert "abc.def" not in redacted
    assert "secreto" not in redacted
    assert "xyz" not in redacted
    assert "ghp_" not in redacted
    assert "***" in redacted


def test_log_file_redacts_token(client, env, token):
    logger = logging.getLogger("etp.test")
    logger.warning("prueba con token=%s", token)
    log_text = (env / "logs" / "backend.log").read_text(encoding="utf-8")
    assert token not in log_text
    assert "token=***" in log_text

    diagnostics = client.get("/api/diagnostics").json()
    joined = "\n".join(diagnostics["logs"]["lines"])
    assert token not in joined
