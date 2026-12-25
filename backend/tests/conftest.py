"""Fixtures de tests: entorno temporal aislado, sin red y sin secretos reales."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import load_bridge
from app.db import reset_initialization_cache
from app.main import app

RAJITO_ID = 3382588642010
PERMIT_SYSTEM_ID = 777777
OUTSIDE_SYSTEM_ID = 999
REEVES_MARKET_ID = 3224557824
FLAG_ONLY_MARKET_ID = 3224558080
DATA_NO_FLAG_MARKET_ID = 3224558090
OUTSIDE_MARKET_ID = 3224558100
CARRIER_MARKET_ID = 3224558110
PERMIT_MARKET_ID = 3224558120


def iso_ago(**kwargs: Any) -> str:
    moment = (datetime.now(UTC) - timedelta(**kwargs)).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("ETP_DATA_DIR", str(tmp_path))
    # Aislar de los journals reales del equipo: el monitor no debe leer datos del usuario en tests.
    empty_journals = tmp_path / "journals-empty"
    empty_journals.mkdir()
    monkeypatch.setenv("ETP_JOURNALS_DIR", str(empty_journals))
    reset_initialization_cache()
    yield tmp_path
    reset_initialization_cache()


@pytest.fixture
def client(env):
    with TestClient(
        app,
        base_url="http://127.0.0.1:8787",
        client=("127.0.0.1", 51000),
    ) as test_client:
        yield test_client


@pytest.fixture
def token(env):
    return load_bridge()["token"]


def _spansh_systems_pages() -> dict[int, dict[str, Any]]:
    updated = iso_ago(days=1)
    filler = [
        {
            "id64": 1000 + i,
            "name": f"Sys {i:03d}",
            "x": float(i),
            "y": 0.5,
            "z": -1.0,
            "security": "High",
            "government": "Democracy",
            "controlling_minor_faction": "Union Cosmos",
            "updated_at": updated,
        }
        for i in range(1, 101)
    ]
    page0 = {"count": 102, "from": 0, "size": 100, "page": 0, "results": filler}
    page1 = {
        "count": 102,
        "from": 100,
        "size": 100,
        "page": 1,
        "results": [
            {
                "id64": RAJITO_ID,
                "name": "Rajito",
                "x": 125.9375,
                "y": -109.96875,
                "z": 21.28125,
                "security": "High",
                "government": "Dictatorship",
                "primary_economy": "Agri",
                "population": 9757465074,
                "controlling_minor_faction": "Union Cosmos",
                "controlling_minor_faction_state": "Boom",
                "updated_at": updated,
                "raw_excluded": "no-debe-guardarse-con-market",
            },
            {
                "id64": PERMIT_SYSTEM_ID,
                "name": "Permit Land",
                "x": 10.0,
                "y": 0.0,
                "z": 0.0,
                "security": "Medium",
                "needs_permit": True,
                "controlling_minor_faction": "Union Cosmos",
                "updated_at": updated,
            },
        ],
    }
    return {0: page0, 1: page1}


def _spansh_stations_pages() -> dict[int, dict[str, Any]]:
    filler = [
        {
            "name": f"Filler Station {i:03d}",
            "system_name": "Rajito",
            "system_id64": RAJITO_ID,
            "controlling_minor_faction": "Union Cosmos",
        }
        for i in range(1, 101)
    ]
    reeves = {
        "name": "Reeves Orbital",
        "system_name": "Rajito",
        "system_id64": RAJITO_ID,
        "market_id": REEVES_MARKET_ID,
        "type": "Orbis Starport",
        "controlling_minor_faction": "Union Cosmos",
        "government": "Dictatorship",
        "has_market": True,
        "has_large_pad": True,
        "large_pads": 7,
        "medium_pads": 12,
        "small_pads": 8,
        "is_planetary": False,
        "distance_to_arrival": 358.19,
        "market": [
            {
                "commodity": "Gold",
                "category": "Metals",
                "buy_price": 0,
                "sell_price": 48000,
                "supply": 0,
                "demand": 123456,
            },
            {
                "commodity": "Gold",
                "category": "Metals",
                "buy_price": 0,
                "sell_price": 49000,
                "supply": 0,
                "demand": 1000,
            },
            {
                "commodity": "Advanced Medicines",
                "category": "Medicines",
                "buy_price": 500,
                "sell_price": 0,
                "supply": 100,
                "demand": 0,
            },
        ],
        "market_updated_at": iso_ago(days=2),
        "prohibited_commodities": [{"name": "Slaves"}],
        "export_commodities": ["gold"],
        "import_commodities": ["advanced_medicines"],
        "services": ["Dock", "Market"],
        "economies": ["Industrial"],
        "primary_economy": "Industrial",
        "visits_6h": 12,
        "visits_24h": 45,
        "visits_7d": 310,
        "visits_30d": 900,
        "visits_all_time": 5000,
        "trending_24h": 1.02,
        "updated_at": iso_ago(hours=5),
    }
    flag_only = {
        "name": "Flag Only Hub",
        "system_id64": RAJITO_ID,
        "market_id": FLAG_ONLY_MARKET_ID,
        "controlling_minor_faction": "Union Cosmos",
        "has_market": True,
    }
    data_no_flag = {
        "name": "Data No Flag Port",
        "system_id64": RAJITO_ID,
        "market_id": DATA_NO_FLAG_MARKET_ID,
        "controlling_minor_faction": "Union Cosmos",
        "market_updated_at": iso_ago(days=20),
        "market": [
            {
                "commodity": "gold",
                "category": "Metals",
                "buy_price": 38000,
                "sell_price": 0,
                "supply": 500,
                "demand": 0,
            }
        ],
    }
    outside = {
        "name": "Fuera Dock",
        "system_name": "Fuera",
        "system_id64": OUTSIDE_SYSTEM_ID,
        "market_id": OUTSIDE_MARKET_ID,
        "controlling_minor_faction": "Union Cosmos",
        "has_market": True,
        "market_updated_at": iso_ago(days=45),
        "market": [
            {
                "commodity": "gold",
                "category": "Metals",
                "buy_price": 37000,
                "sell_price": 41000,
                "supply": 100,
                "demand": 200,
            }
        ],
        "is_planetary": True,
    }
    carrier = {
        "name": "Carrier X",
        "system_id64": RAJITO_ID,
        "market_id": CARRIER_MARKET_ID,
        "controlling_minor_faction": "Union Cosmos",
        "type": "Drake-Class Carrier",
        "carrier_name": "X-ABC",
        "carrier_docking_access": "Friends",
        "has_market": True,
        "market_updated_at": iso_ago(days=120),
        "market": [
            {
                "commodity": "gold",
                "category": "Metals",
                "buy_price": 36000,
                "sell_price": 42000,
                "supply": 50,
                "demand": 80,
            }
        ],
    }
    permit = {
        "name": "Permit Dock",
        "system_id64": PERMIT_SYSTEM_ID,
        "market_id": PERMIT_MARKET_ID,
        "controlling_minor_faction": "Union Cosmos",
        "has_market": True,
        "market_updated_at": iso_ago(days=1),
        "market": [
            {
                "commodity": "gold",
                "buy_price": 35000,
                "sell_price": 40000,
                "supply": 10,
                "demand": 10,
            }
        ],
    }
    page0 = {"count": 106, "from": 0, "size": 100, "page": 0, "results": filler}
    page1 = {
        "count": 106,
        "from": 100,
        "size": 100,
        "page": 1,
        "results": [reeves, flag_only, data_no_flag, outside, carrier, permit],
    }
    return {0: page0, 1: page1}


class MockSpansh:
    """Transporte simulado de Spansh para tests sin red."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.system_records: dict[int, dict[str, Any]] = {
            OUTSIDE_SYSTEM_ID: {
                "id64": OUTSIDE_SYSTEM_ID,
                "name": "Fuera",
                "coords": {"x": 10.0, "y": 0.0, "z": 0.0},
                "security": "Low",
                "government": "Democracy",
                "controlling_minor_faction": "Other Faction",
                "updated_at": iso_ago(days=1),
            }
        }
        self.station_records: dict[int, dict[str, Any]] = {}
        self.fail_station: set[int] = set()
        self.fail_system: set[int] = set()
        self.fail_search: set[str] = set()
        self._systems = _spansh_systems_pages()
        self._stations = _spansh_stations_pages()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            page = int(body.get("page", 0))
            self.calls.append(
                (
                    "POST",
                    path,
                    {
                        "page": page,
                        "size": body.get("size"),
                        "filters": body.get("filters"),
                    },
                )
            )
            if path in self.fail_search:
                return httpx.Response(500, json={"error": "fallo simulado"})
            source = self._systems if path.endswith("/systems/search") else self._stations
            data = source.get(page)
            if data is None:
                return httpx.Response(
                    200,
                    json={"count": 0, "from": page * 100, "size": 100, "results": []},
                )
            return httpx.Response(200, json=data)
        self.calls.append(("GET", path, {}))
        if path.startswith("/api/station/"):
            market_id = int(path.rsplit("/", 1)[1])
            if market_id in self.fail_station:
                return httpx.Response(500, json={"error": "fallo simulado"})
            record = self.station_records.get(market_id)
            if record is None:
                return httpx.Response(404, json={"error": "no encontrada"})
            return httpx.Response(200, json={"record": record})
        if path.startswith("/api/system/"):
            system_id = int(path.rsplit("/", 1)[1])
            if system_id in self.fail_system:
                return httpx.Response(500, json={"error": "fallo simulado"})
            record = self.system_records.get(system_id)
            if record is None:
                return httpx.Response(404, json={"error": "no encontrado"})
            return httpx.Response(200, json={"record": record})
        return httpx.Response(404, json={"error": "ruta desconocida"})

    def detail_calls(self) -> list[str]:
        return [path for method, path, _ in self.calls if method == "GET"]


@pytest.fixture
def spansh_mock(monkeypatch):
    from app.sources import spansh as spansh_module

    mock = MockSpansh()
    transport = httpx.MockTransport(mock.handler)

    def fake_build_client(**kwargs: Any):
        kwargs.setdefault("transport", transport)
        kwargs["sleep"] = lambda _seconds: None
        kwargs["min_interval"] = 0.0
        kwargs["max_retries"] = 0
        return spansh_module.SpanshClient(**kwargs)

    monkeypatch.setattr(spansh_module, "build_client", fake_build_client)
    return mock
