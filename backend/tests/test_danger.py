"""Tests unitarios de peligrosidad (RN-04): puntos, estado, desconocido y etiquetas."""

from __future__ import annotations

from app.services.danger import danger_for_system, max_danger


def test_security_base_points_and_labels():
    assert danger_for_system({"security": "High"})["score"] == 0
    assert danger_for_system({"security": "High"})["label"] == "Bajo"
    assert danger_for_system({"security": "Medium"})["score"] == 15
    assert danger_for_system({"security": "Medium"})["label"] == "Bajo"
    low = danger_for_system({"security": "Low"})
    assert low["score"] == 30
    assert low["label"] == "Medio"
    anarchy = danger_for_system({"security": "Anarchy"})
    assert anarchy["score"] == 50
    assert anarchy["label"] == "Alto"


def test_war_states_add_10_once():
    for state in ("War", "CivilWar", "Outbreak"):
        item = danger_for_system({"security": "Low", "controlling_minor_faction_state": state})
        assert item["score"] == 40, state
        assert item["label"] == "Medio"
        assert item["state"] == state
        war_factors = [f for f in item["factors"] if f["code"] == "state_war"]
        assert len(war_factors) == 1
        assert war_factors[0]["points"] == 10


def test_anarchy_plus_war_is_60_alto():
    item = danger_for_system({"security": "Anarchy", "controlling_minor_faction_state": "War"})
    assert item["score"] == 60
    assert item["label"] == "Alto"
    assert item["unknown"] is False


def test_non_war_states_do_not_add_points():
    for state in (
        "Boom",
        "Expansion",
        "Investment",
        "Retreat",
        "Lockdown",
        "Civil Unrest",
        "Election",
        "None",
        None,
        "",
    ):
        item = danger_for_system({"security": "High", "controlling_minor_faction_state": state})
        assert item["score"] == 0
        assert len(item["factors"]) == 1


def test_uses_controlling_state_not_system_state():
    item = danger_for_system(
        {
            "security": "High",
            "state": "War",
            "controlling_minor_faction_state": "Boom",
        }
    )
    assert item["score"] == 0
    assert item["state"] == "Boom"


def test_unknown_security_is_null_not_20():
    for value in (None, "", "Desconocida", 123):
        item = danger_for_system(
            {"security": value, "controlling_minor_faction_state": "War", "government": "Democracy"}
        )
        assert item["score"] is None
        assert item["label"] == "Desconocido"
        assert item["unknown"] is True
        assert item["factors"] == []


def test_government_and_state_are_included():
    item = danger_for_system(
        {"security": "High", "government": "Dictatorship", "controlling_minor_faction_state": "War"}
    )
    assert item["government"] == "Dictatorship"
    assert item["state"] == "War"
    assert item["security"] == "High"
    assert item["factors"][1] == {
        "code": "state_war",
        "label": "Estado de guerra de la facción controladora",
        "points": 10,
    }


def test_max_danger_unknown_propagates():
    high = danger_for_system({"security": "High"})
    low = danger_for_system({"security": "Low"})
    unknown = danger_for_system({"security": None})
    assert max_danger([high, low])["score"] == 30
    result = max_danger([high, unknown, low])
    assert result["unknown"] is True
    assert result["score"] is None
    assert max_danger([])["unknown"] is True
