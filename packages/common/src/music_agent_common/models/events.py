"""Playback event shape for ingest via ``POST /events``."""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EventType(StrEnum):
    TRACK_STARTED = "track_started"
    TRACK_COMPLETED = "track_completed"
    TRACK_SKIPPED = "track_skipped"


class Event(BaseModel):
    """A single playback event. ``user_id`` is bound server-side, never sent."""

    model_config = ConfigDict(extra="forbid")

    catalog_id: str
    type: EventType
    position_s: int | None = None
    context: dict[str, Any] | None = None
    occurred_at: dt.datetime = Field(description="ISO-8601 UTC timestamp")
