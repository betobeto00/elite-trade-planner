"""Modelos Pydantic de entrada/salida."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class EndpointUnit(BaseModel):
    """Extremo de ruta: estación (market_id o system_name+station_name) o sistema."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["station", "system"]
    market_id: int | None = Field(default=None, ge=1, le=10**15)
    system_id64: int | None = Field(default=None, ge=1, le=2**62)
    system_name: str | None = Field(default=None, max_length=128)
    station_name: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def _check_identifier(self) -> EndpointUnit:
        if self.type == "station":
            has_market = self.market_id is not None
            has_names = self.system_name is not None and self.station_name is not None
            if not (has_market or has_names):
                raise ValueError(
                    "Una estación requiere market_id o system_name junto con station_name"
                )
        elif self.system_id64 is None and not self.system_name:
            raise ValueError("Un sistema requiere system_id64 o system_name")
        return self


class LoopsRequest(BaseModel):
    """Solicitud del planificador local de loops (campos omitidos usan ajustes/comandante)."""

    model_config = ConfigDict(extra="forbid")

    origin: EndpointUnit
    destination: EndpointUnit | None = None
    search_radius_ly: float | None = Field(default=None, gt=0, le=10000)
    max_hop_distance_ly: float | None = Field(default=None, gt=0, le=10000)
    cargo_capacity: int | None = Field(default=None, ge=1, le=100000)
    credits: int | None = Field(default=None, ge=0, le=10**15)
    max_price_age_days: float | None = Field(default=None, ge=0, le=36500)
    include_unknown_freshness: bool = False
    requires_large_pad: bool | None = None
    allow_planetary: bool | None = None
    allow_player_owned: bool | None = None
    allow_restricted_access: bool | None = None
    allow_permit_systems: bool | None = None
    allow_prohibited: bool | None = None
    max_distance_to_arrival_ls: float | None = Field(default=None, ge=0, le=10_000_000)
    min_supply: int | None = Field(default=None, ge=1, le=1_000_000_000)
    min_demand: int | None = Field(default=None, ge=1, le=1_000_000_000)
    max_danger: int | None = Field(default=None, ge=0, le=100)
    loop_size: int | None = Field(default=None, ge=2, le=5)
    top: int | None = Field(default=None, ge=1, le=50)
    max_candidates: int | None = Field(default=None, ge=1, le=20)
    simulation: bool = False
