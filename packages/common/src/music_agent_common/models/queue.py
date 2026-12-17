"""Queue snapshot + write-result shapes (mirrors queue-mcp in the contracts doc)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from music_agent_common.models.tracks import TrackSummary


class QueueItem(BaseModel):
    """One upcoming slot: which track and what selected it."""

    model_config = ConfigDict(extra="forbid")

    catalog_id: str
    selected_by: str  # e.g. "slot_rule:rahman", "free_slot:scorer"
    track: TrackSummary | None = None


class NowPlaying(BaseModel):
    model_config = ConfigDict(extra="forbid")

    catalog_id: str
    selected_by: str
    position_s: int = 0
    track: TrackSummary | None = None


class QueueSnapshot(BaseModel):
    """Return shape of ``GET /queue`` / queue-mcp ``get_queue``."""

    model_config = ConfigDict(extra="forbid")

    now_playing: NowPlaying | None = None
    upcoming: list[QueueItem] = Field(default_factory=list)
    session_position: int = 0


class RejectedTrack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    catalog_id: str
    why: str  # e.g. "not_playable_in_region", "duplicate", "is_now_playing"


class QueueWriteResult(BaseModel):
    """Return shape of the shared queue writer / queue-mcp ``set_next_tracks``."""

    model_config = ConfigDict(extra="forbid")

    queued: list[QueueItem] = Field(default_factory=list)
    rejected: list[RejectedTrack] = Field(default_factory=list)
    # False + idempotent_replay=True when a duplicate request_id short-circuits.
    applied: bool = True
    idempotent_replay: bool = False
