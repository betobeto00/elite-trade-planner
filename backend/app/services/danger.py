"""Índice de peligrosidad explicable 0–100 (RN-04)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypedDict

SECURITY_POINTS = {"High": 0, "Medium": 15, "Low": 30, "Anarchy": 50}
SECURITY_LABELS = {
    "High": "Seguridad alta",
    "Medium": "Seguridad media",
    "Low": "Seguridad baja",
    "Anarchy": "Anarquía",
}
SECURITY_CODES = {
    "High": "security_high",
    "Medium": "security_medium",
    "Low": "security_low",
    "Anarchy": "security_anarchy",
}
WAR_STATES = {"war", "civilwar", "outbreak"}


class DangerFactor(TypedDict):
    code: str
    label: str
    points: int


class Danger(TypedDict):
    score: int | None
    label: str
    security: str | None
    government: str | None
    state: str | None
    unknown: bool
    factors: list[DangerFactor]


def _label_for(score: int) -> str:
    if score <= 24:
        return "Bajo"
    if score <= 49:
        return "Medio"
    if score <= 74:
        return "Alto"
    return "Crítico"


def _get(system: Mapping[str, Any] | object, key: str) -> Any:
    if isinstance(system, Mapping):
        return system.get(key)
    return getattr(system, key, None)


def danger_for_system(system: Mapping[str, Any] | object) -> Danger:
    """Calcula peligro desde security y controlling_minor_faction_state.

    `state` se lee de controlling_minor_faction_state (el state de systems/search viene nulo en UC).
    Sin security => score null, label Desconocido, unknown true, sin puntos base.
    """
    security_raw = _get(system, "security")
    if isinstance(security_raw, str) and security_raw.strip():
        security: str | None = security_raw.strip().title()
    else:
        security = None
    government = _get(system, "government")
    state_raw = _get(system, "controlling_minor_faction_state")
    state = str(state_raw).strip() if isinstance(state_raw, str) and state_raw.strip() else None

    if security not in SECURITY_POINTS:
        return {
            "score": None,
            "label": "Desconocido",
            "security": security,
            "government": government,
            "state": state,
            "unknown": True,
            "factors": [],
        }

    factors: list[DangerFactor] = [
        {
            "code": SECURITY_CODES[security],
            "label": SECURITY_LABELS[security],
            "points": SECURITY_POINTS[security],
        }
    ]
    if state and state.casefold() in WAR_STATES:
        factors.append(
            {
                "code": "state_war",
                "label": "Estado de guerra de la facción controladora",
                "points": 10,
            }
        )

    score = max(0, min(100, sum(f["points"] for f in factors)))
    return {
        "score": score,
        "label": _label_for(score),
        "security": security,
        "government": government,
        "state": state,
        "unknown": False,
        "factors": factors,
    }


def max_danger(items: list[Danger]) -> Danger:
    """Agrega peligro por máximo; un desconocido vuelve desconocido el resultado."""
    if not items:
        return danger_for_system({})
    unknown = [d for d in items if d["unknown"] or d["score"] is None]
    if unknown:
        return dict(unknown[0])  # type: ignore[return-value]
    return dict(max(items, key=lambda d: d["score"] or 0))  # type: ignore[return-value]
