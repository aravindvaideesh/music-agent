"""Scheduling rule shapes (contracts doc §3).

``spec`` is a discriminated shape per ``type``; the three variants are modeled
explicitly so the boundary rejects malformed rules before they reach the
scheduler.
"""

from __future__ import annotations

import datetime as dt
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from music_agent_common.models.tracks import Era, MoodTag, TempoClass


class RuleType(StrEnum):
    SLOT = "slot"
    FILTER = "filter"
    BOOST = "boost"


class RuleScope(StrEnum):
    SESSION = "session"
    PERSISTENT = "persistent"


class CreatedBy(StrEnum):
    USER_COMMAND = "user_command"
    AGENT_CURATION = "agent_curation"


class SlotSpec(BaseModel):
    """``{"every": 3, "pool_id": "rahman"}`` — deterministic slot assignment."""

    model_config = ConfigDict(extra="forbid")

    every: int = Field(ge=2, description="Place a pool track on every Nth slot; N >= 2.")
    pool_id: str


class _FilterExclude(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mood_tags: list[MoodTag] | None = None
    tempo_class: TempoClass | None = None


class FilterSpec(BaseModel):
    """``{"exclude": {...}}`` — applies to all draws including free slots."""

    model_config = ConfigDict(extra="forbid")

    exclude: _FilterExclude


class _BoostMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    era: Era | None = None
    tempo_class: TempoClass | None = None
    mood_tags: list[MoodTag] | None = None


class BoostSpec(BaseModel):
    """``{"match": {...}, "weight": 1.5}`` — multiplies free-slot scores."""

    model_config = ConfigDict(extra="forbid")

    match: _BoostMatch
    weight: float = Field(gt=0)


class Rule(BaseModel):
    """A persisted rule as returned by rules-mcp."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    type: RuleType
    spec: SlotSpec | FilterSpec | BoostSpec
    priority: int = 0
    ttl_expires_at: dt.datetime | None = None
    scope: RuleScope
    created_by: CreatedBy
    source_utterance: str | None = None
