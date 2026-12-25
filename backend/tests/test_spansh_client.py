"""Tests del cliente Spansh: rate limit global, reintentos, timeouts y parseo (sin red)."""

from __future__ import annotations

import json

import httpx
import pytest

from app.sources import spansh


def make_client(handler, **kwargs):
    kwargs.setdefault("transport", httpx.MockTransport(handler))
    kwargs.setdefault("sleep", lambda _seconds: None)
    kwargs.setdefault("min_interval", 0.0)
    kwargs.setdefault("max_retries", 0)
    return spansh.SpanshClient(**kwargs)


def test_rate_limiter_enforces_global_interval(monkeypatch):
    monkeypatch.setattr(spansh, "_last_request_at", 0.0)
    sleeps: list[float] = []

    def handler(request):
        return httpx.Response(200, json={"count": 0, "results": []})

    with make_client(handler, min_interval=5.0, sleep=sleeps.append) as client:
        client.search_systems(faction="Union Cosmos")
        assert sleeps == []
        client.search_systems(faction="Union Cosmos")
    assert len(sleeps) == 1
    assert 4.0 <= sleeps[0] <= 5.1


def test_search_posts_filters_and_validates_path():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"count": 0, "results": []})

    with make_client(handler) as client:
        client.search_systems(faction="Union Cosmos", page=2, size=100)
        client.search_stations(faction="Union Cosmos", page=0, size=100)

    assert seen[0].url.path == "/api/systems/search"
    assert seen[1].url.path == "/api/stations/search"
    body = json.loads(seen[0].content)
    assert body == {
        "filters": {"controlling_minor_faction": {"value": "Union Cosmos"}},
        "size": 100,
        "page": 2,
    }
    assert "EliteTradePlanner" in seen[0].headers["user-agent"]


def test_retry_on_5xx_then_success():
    calls = {"n": 0}
    sleeps: list[float] = []

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json={"error": "temporal"})
        return httpx.Response(200, json={"count": 1, "results": []})

    with make_client(handler, max_retries=2, sleep=sleeps.append) as client:
        data = client.search_systems(faction="Union Cosmos")
    assert data["count"] == 1
    assert calls["n"] == 2
    assert sleeps == [1.0]


def test_retry_after_header_is_respected():
    calls = {"n": 0}
    sleeps: list[float] = []

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={})
        return httpx.Response(200, json={"results": []})

    with make_client(handler, max_retries=1, sleep=sleeps.append) as client:
        client.search_stations(faction="Union Cosmos")
    assert calls["n"] == 2
    assert sleeps == [2.0]


def test_4xx_is_not_retried():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(400, json={"error": "Invalid request"})

    with make_client(handler, max_retries=3) as client:
        with pytest.raises(spansh.SpanshError) as info:
            client.search_systems(faction="Union Cosmos")
    assert info.value.status_code == 400
    assert calls["n"] == 1


def test_timeout_is_retried_and_exhausted():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        raise httpx.ReadTimeout("timeout", request=request)

    with make_client(handler, max_retries=2, sleep=lambda _s: None) as client:
        with pytest.raises(spansh.SpanshError) as info:
            client.search_systems(faction="Union Cosmos")
    assert "Tiempo de espera" in str(info.value)
    assert calls["n"] == 3


def test_retries_exhausted_on_5xx():
    def handler(request):
        return httpx.Response(502, json={})

    with make_client(handler, max_retries=1) as client:
        with pytest.raises(spansh.SpanshError) as info:
            client.get_station(3224557824)
    assert info.value.status_code == 502


def test_invalid_json_raises_spansh_error():
    def handler(request):
        return httpx.Response(200, content=b"no-json")

    with make_client(handler) as client:
        with pytest.raises(spansh.SpanshError):
            client.get_system(1)


def test_detail_endpoints_unwrap_record():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/station/3224557824":
            return httpx.Response(
                200, json={"record": {"market_id": 3224557824, "market": []}}
            )
        if request.url.path == "/api/system/3382588642010":
            return httpx.Response(200, json={"id64": 3382588642010, "coords": {}})
        return httpx.Response(404, json={})

    with make_client(handler) as client:
        station = client.get_station(3224557824)
        system = client.get_system(3382588642010)
    assert station["market_id"] == 3224557824
    assert system["id64"] == 3382588642010
