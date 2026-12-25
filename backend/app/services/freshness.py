"""Frescura de mercados: normalización de fechas, clasificación y etiquetas en español."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict

FRESH_MAX_DAYS = 7
RECENT_MAX_DAYS = 30
OLD_MAX_DAYS = 90

STATUS_LABEL_ES = {
    "fresh": "fresco",
    "recent": "reciente",
    "old": "antiguo",
    "stale": "obsoleto",
    "unknown": "desconocido",
}


class Freshness(TypedDict):
    market_updated_at: str | None
    age_days: float | None
    status: str
    label: str
    source: str


def utc_now() -> datetime:
    return datetime.now(UTC)


def parse_timestamp(value: Any) -> datetime | None:
    """Convierte ISO UTC/con zona/sin zona (se asume UTC) o epoch segundos a datetime UTC."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            return None
        dt = datetime.fromtimestamp(value, tz=UTC)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            if text.isdigit() or (text[0] in "+-" and text[1:].replace(".", "", 1).isdigit()):
                return datetime.fromtimestamp(float(text), tz=UTC)
            normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
            dt = datetime.fromisoformat(normalized)
        except (ValueError, OverflowError, OSError):
            return None
    else:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_iso_utc(value: Any) -> str | None:
    """Normaliza cualquier fecha soportada a ISO 8601 UTC con 'Z'."""
    dt = parse_timestamp(value)
    if dt is None:
        return None
    iso = dt.isoformat()
    if iso.endswith("+00:00"):
        iso = iso[:-6] + "Z"
    return iso


def _label_for(age_days: float | None) -> str:
    if age_days is None:
        return "Sin fecha de actualización"
    if age_days < 1 / 1440:
        return "Actualizado hace menos de un minuto"
    if age_days < 1 / 24:
        minutes = max(1, int(round(age_days * 1440)))
        return f"Actualizado hace {minutes} minuto" + ("" if minutes == 1 else "s")
    if age_days < 1:
        hours = max(1, int(round(age_days * 24)))
        return f"Actualizado hace {hours} hora" + ("" if hours == 1 else "s")
    days = max(1, int(round(age_days)))
    return f"Actualizado hace {days} día" + ("" if days == 1 else "s")


def classify_freshness(
    market_updated_at: Any,
    now: datetime | None = None,
    source: str | None = None,
) -> Freshness:
    """Clasifica la frescura con umbrales 7/30/90 días. Sin fecha => unknown nunca fresh."""
    current = parse_timestamp(now) if now is not None else utc_now()
    if current is None:
        current = utc_now()
    dt = parse_timestamp(market_updated_at)
    src = source if source in {"spansh", "edmc", "eddn", "capi", "manual"} else "unknown"
    if dt is None:
        return {
            "market_updated_at": None,
            "age_days": None,
            "status": "unknown",
            "label": _label_for(None),
            "source": "unknown",
        }

    age_days = max(0.0, (current - dt).total_seconds() / 86400.0)
    if age_days <= FRESH_MAX_DAYS:
        status = "fresh"
    elif age_days <= RECENT_MAX_DAYS:
        status = "recent"
    elif age_days <= OLD_MAX_DAYS:
        status = "old"
    else:
        status = "stale"
    return {
        "market_updated_at": to_iso_utc(dt),
        "age_days": round(age_days, 2),
        "status": status,
        "label": _label_for(age_days),
        "source": src,
    }


_SEVERITY = {"unknown": 5, "stale": 4, "old": 3, "recent": 2, "fresh": 1}


def worst_freshness(items: list[Freshness]) -> Freshness:
    """Devuelve la peor frescura: unknown gana; si no, la de mayor edad."""
    if not items:
        return classify_freshness(None)
    worst = items[0]
    for item in items[1:]:
        worst_sev = _SEVERITY.get(worst["status"], 0)
        item_sev = _SEVERITY.get(item["status"], 0)
        if item_sev > worst_sev:
            worst = item
        elif item_sev == worst_sev and worst_sev != 5:
            if (item["age_days"] or 0) > (worst["age_days"] or 0):
                worst = item
    return dict(worst)  # type: ignore[return-value]


def age_since(timestamp: Any, now: datetime | None = None) -> timedelta | None:
    dt = parse_timestamp(timestamp)
    if dt is None:
        return None
    current = parse_timestamp(now) if now is not None else utc_now()
    return (current or utc_now()) - dt
