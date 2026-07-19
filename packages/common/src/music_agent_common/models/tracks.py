"""Track shapes and the shared ``track_filters`` vocabulary (contracts doc)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Language(StrEnum):
    TAMIL = "tamil"
    HINDI = "hindi"
    TELUGU = "telugu"
    MALAYALAM = "malayalam"
    ENGLISH = "english"


class Era(StrEnum):
    PRE_90S = "pre_90s"
    NINETIES = "90s"
    TWO_THOUSANDS = "2000s"
    TWENTY_TENS = "2010s"
    RECENT = "recent"


class TempoClass(StrEnum):
    SLOW = "slow"
    MID = "mid"
    HIGH = "high"


class MoodTag(StrEnum):
    MELODY = "melody"
    ROMANTIC = "romantic"
    ENERGETIC = "energetic"
    DEVOTIONAL = "devotional"
    SAD = "sad"
    CLASSICAL = "classical"
    FOLK = "folk"
    PEPPY = "peppy"


class TrackAttributes(BaseModel):
    """Offline-derived attributes used for similarity reasoning."""

    model_config = ConfigDict(extra="forbid")

    tempo_class: TempoClass | None = None
    mood_tags: list[MoodTag] = Field(default_factory=list)
    language: Language | None = None


class TrackSummary(BaseModel):
    """The canonical track shape returned by catalog/taste/queue tools."""

    model_config = ConfigDict(extra="forbid")

    catalog_id: str
    title: str
    album: str | None = None
    primary_artist: str | None = None
    composer: str | None = None
    year: int | None = None
    duration_s: int | None = None
    attributes: TrackAttributes = Field(default_factory=TrackAttributes)
    user_affinity: float | None = None


class TrackFilters(BaseModel):
    """Shared ``track_filters`` filter object used by catalog tools."""

    model_config = ConfigDict(extra="forbid")

    language: Language | None = None
    era: Era | None = None
    tempo_class: TempoClass | None = None
    mood_tags: list[MoodTag] | None = None
