"""Clave canónica de commodities y nombre visible (independiente de la fuente)."""

from __future__ import annotations

import re
import unicodedata

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_MAX_LEN = 128


def commodity_key(name: object) -> str:
    """Convierte un nombre de commodity en su clave canónica estable.

    Minúsculas ASCII, signos y espacios colapsados a '_' y sin guiones bajos en los extremos.
    Ej.: "Advanced Medicines" y "advanced_medicines" -> "advanced_medicines"; "gold" -> "gold".
    """
    if not isinstance(name, str):
        return ""
    text = unicodedata.normalize("NFKD", name)
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    return _NON_ALNUM.sub("_", text).strip("_")[:_MAX_LEN]


def display_name(name: object, fallback: object = None) -> str | None:
    """Nombre visible legible: quita espacios extra y capitaliza claves en minúscula."""
    for candidate in (name, fallback):
        if not isinstance(candidate, str):
            continue
        cleaned = " ".join(candidate.split())
        if not cleaned:
            continue
        if cleaned.startswith("$") and cleaned.endswith(";"):
            continue
        if "_" in cleaned or cleaned.islower():
            cleaned = " ".join(
                part.capitalize() for part in cleaned.replace("_", " ").split() if part
            )
        return cleaned[:_MAX_LEN]
    return None
