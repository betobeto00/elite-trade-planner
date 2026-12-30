"""Esquemas Pydantic v2 para validar el seed curado del catálogo."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RequirementKind = Literal[
    "activity_rank",
    "superpower_rank",
    "faction_reputation",
    "permit",
    "commodity",
    "material_item",
    "mining_tonnes",
    "markets_visited",
    "bounty_bonds",
    "distance_ly",
    "credits",
    "other",
]


class SeedModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MaterialAliasEntry(SeedModel):
    alias_key: str
    material_key: str
    note: str | None = None


class MaterialAliasesFile(SeedModel):
    version: str | None = None
    aliases: list[MaterialAliasEntry] = Field(default_factory=list)


class BlueprintAliasEntry(SeedModel):
    module_type: str
    alias_key: str
    blueprint_id: str
    source: str | None = None
    notes: str | None = None


class BlueprintAliasesFile(SeedModel):
    version: str | None = None
    aliases: list[BlueprintAliasEntry] = Field(default_factory=list)


class ExperimentalAliasEntry(SeedModel):
    module_type: str
    alias_key: str
    experimental_id: str
    source: str | None = None
    notes: str | None = None


class ExperimentalAliasesFile(SeedModel):
    version: str | None = None
    aliases: list[ExperimentalAliasEntry] = Field(default_factory=list)


class ModuleMappingEntry(SeedModel):
    item_symbol: str
    module_type: str
    display_en: str | None = None
    display_es: str | None = None
    default_size: int | None = None
    default_class: int | None = None
    notes: str | None = None


class ModuleMappingsFile(SeedModel):
    version: str | None = None
    source: str | None = None
    mappings: list[ModuleMappingEntry] = Field(default_factory=list)


class RequirementSeed(SeedModel):
    kind: RequirementKind
    target: str | None = None
    value: str | None = None
    quantity: int | None = None
    unit: str | None = None
    item_key: str | None = None
    item_name: str | None = None
    auto_detectable: bool = False
    mandatory: bool = True
    notes: str | None = None
    sort_order: int | None = None
    source_url: str | None = None
    verified_at: str | None = None


class EngineerSeed(SeedModel):
    id: str
    ed_id: int | None = None
    edengineer_name: str
    journal_name: str | None = None
    display_name: str | None = None
    system: str | None = None
    station: str | None = None
    region: Literal["bubble", "colonia", "other"] = "bubble"
    domain: Literal["ship", "on_foot"] = "ship"
    discovered: str | None = None
    notes: str | None = None
    needs_review: bool = False
    requirements: list[RequirementSeed] = Field(default_factory=list)
    source_url: str | None = None
    verified_at: str | None = None


class ReferralSeed(SeedModel):
    engineer_id: str
    referrer_id: str
    rank_required: int = 3
    rank_progress_required: float = 33.34
    notes: str | None = None


class EngineersFile(SeedModel):
    version: str | None = None
    verified_at: str | None = None
    engineers: list[EngineerSeed] = Field(default_factory=list)
    referrals: list[ReferralSeed] = Field(default_factory=list)


class VersionFileEntry(SeedModel):
    url: str | None = None
    sha256: str | None = None
    rows: int | None = None


class EDEngineerVersionFile(SeedModel):
    source: str | None = None
    repository: str | None = None
    commit: str | None = None
    version: str | None = None
    downloaded_at: str | None = None
    files: dict[str, VersionFileEntry] = Field(default_factory=dict)


class CatalogRefreshRequest(SeedModel):
    source: Literal["bundled"] = "bundled"


class ImportBuildRequest(SeedModel):
    name: str | None = None
    source_format: str
    payload: Any


class BuildRenameRequest(SeedModel):
    name: str = Field(min_length=1)


class CommanderRefreshRequest(SeedModel):
    journal_dir: str | None = None


class SettingsUpdate(SeedModel):
    journal_dir: str | None = None
    include_colonia_default: bool | None = None

