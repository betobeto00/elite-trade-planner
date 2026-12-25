"""Modelos Pydantic de entrada/salida."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class IngestEvent(BaseModel):
    """Evento sanitizado del plugin EDMC (lista blanca de campos)."""

    model_config = ConfigDict(extra="ignore")

    event_uid: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")
    kind: Literal["journal", "dashboard", "cmdr_data"]
    event_type: str | None = Field(default=None, max_length=64)
    event_timestamp: str | None = Field(default=None, max_length=64)
    system: str | None = Field(default=None, max_length=128)
    station: str | None = Field(default=None, max_length=128)
    entry: dict[str, Any] | None = None
    summary: dict[str, Any] | None = None
    state: dict[str, Any] | None = None


class IngestBatch(BaseModel):
    """Lote de eventos del puente EDMC (máximo 200 eventos; 2 MB controlados antes de parsear)."""

    model_config = ConfigDict(extra="ignore")

    batch_id: str | None = Field(default=None, max_length=64)
    plugin_version: str | None = Field(default=None, max_length=32)
    commander: str | None = Field(default=None, max_length=128)
    events: list[IngestEvent]
