"""Pydantic v2 models used at service boundaries.

These validate every value crossing a service edge (API request/response, MCP
tool input/output, event ingest). They mirror the shapes in
``docs/mcp-tool-contracts.md`` and the enum-like columns in ``db.models``.
"""

from music_agent_common.models.events import Event, EventType
from music_agent_common.models.queue import (
    NowPlaying,
    QueueItem,
    QueueSnapshot,
    QueueWriteResult,
    RejectedTrack,
)
from music_agent_common.models.rules import (
    BoostSpec,
    CreatedBy,
    FilterSpec,
    Rule,
    RuleScope,
    RuleType,
    SlotSpec,
)
from music_agent_common.models.tracks import (
    Era,
    Language,
    MoodTag,
    TempoClass,
    TrackAttributes,
    TrackFilters,
    TrackSummary,
)

__all__ = [
    "BoostSpec",
    "CreatedBy",
    "Era",
    "Event",
    "EventType",
    "FilterSpec",
    "Language",
    "MoodTag",
    "NowPlaying",
    "QueueItem",
    "QueueSnapshot",
    "QueueWriteResult",
    "RejectedTrack",
    "Rule",
    "RuleScope",
    "RuleType",
    "SlotSpec",
    "TempoClass",
    "TrackAttributes",
    "TrackFilters",
    "TrackSummary",
]
