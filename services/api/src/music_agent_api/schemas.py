"""Request/response models for the API surface."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from music_agent_common.models.events import Event
from music_agent_common.models.queue import QueueSnapshot


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    apple_storefront: str = "us"
    timezone: str = "UTC"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID


class TokenResponse(BaseModel):
    token: str
    user_id: uuid.UUID
    expires_at: dt.datetime


class MusicTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(description="Apple Music user token (MusicKit).")


class EventsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[Event]


class EventsResponse(BaseModel):
    ingested: int
    queue: QueueSnapshot


class RuleView(BaseModel):
    """A rule as surfaced in the UI (GET /rules)."""

    rule_id: uuid.UUID
    type: str
    spec: dict[str, Any]
    priority: int
    scope: str
    created_by: str
    source_utterance: str | None
    ttl_expires_at: dt.datetime | None
    deactivated_at: dt.datetime | None


class RulesResponse(BaseModel):
    rules: list[RuleView]
