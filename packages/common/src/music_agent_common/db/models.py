"""SQLAlchemy ORM models — the Postgres schema (spec §5).

One class per table. Conventions:

- All timestamps are ``timestamptz`` (``DateTime(timezone=True)``).
- UUID primary keys default to ``gen_random_uuid()`` server-side (native in
  Postgres 13+).
- ``created_at`` / ``updated_at`` default to ``now()`` server-side; ``updated_at``
  also refreshes on update.
- Enum-like columns are plain ``text``; allowed values are enforced by Pydantic
  enums at the service boundary (see ``music_agent_common.models``), not PG enums.
- ``pools`` and ``pool_tracks`` are global/shared (no ``user_id``); every other
  table is per-user.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime

from music_agent_common.db.base import Base

# Reusable column type aliases for readability.
_TZ = DateTime(timezone=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    apple_storefront: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(_TZ, server_default=func.now())


class Session(Base):
    """Opaque session token; only the SHA-256 hash is stored."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(_TZ)


class MusicToken(Base):
    """Apple Music user token, encrypted at rest."""

    __tablename__ = "music_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    encrypted_token: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[dt.datetime] = mapped_column(
        _TZ, server_default=func.now(), onupdate=func.now()
    )


class Event(Base):
    """Raw playback events ingested from the iOS client."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    catalog_id: Mapped[str] = mapped_column(Text)
    # track_started | track_completed | track_skipped
    type: Mapped[str] = mapped_column(Text)
    position_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    context: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    occurred_at: Mapped[dt.datetime] = mapped_column(_TZ)

    __table_args__ = (
        Index("ix_events_user_id_occurred_at", "user_id", text("occurred_at DESC")),
    )


class ListenSession(Base):
    """A listening session; resets after 4 hours of inactivity (spec §7)."""

    __tablename__ = "listen_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[dt.datetime] = mapped_column(_TZ, server_default=func.now())
    position_counter: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Per-pool decay window of recent draws.
    recent_draws: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class Rule(Base):
    """A scheduling rule; deactivated, never deleted (spec §12)."""

    __tablename__ = "rules"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    type: Mapped[str] = mapped_column(Text)  # slot | filter | boost
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    priority: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    scope: Mapped[str] = mapped_column(Text)  # session | persistent
    ttl_expires_at: Mapped[dt.datetime | None] = mapped_column(_TZ, nullable=True)
    source_utterance: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(Text)  # user_command | agent_curation
    deactivated_at: Mapped[dt.datetime | None] = mapped_column(_TZ, nullable=True)


class Pool(Base):
    """A curated song pool. Global/shared across users."""

    __tablename__ = "pools"

    pool_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class PoolTrack(Base):
    """A track within a pool. Global/shared across users."""

    __tablename__ = "pool_tracks"

    pool_id: Mapped[str] = mapped_column(
        ForeignKey("pools.pool_id"), primary_key=True
    )
    catalog_id: Mapped[str] = mapped_column(Text, primary_key=True)
    # DB column is ``metadata``; attribute is renamed because ``metadata`` is
    # reserved on SQLAlchemy declarative classes.
    track_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONB, nullable=True
    )
    global_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)


class UserTrackStat(Base):
    """Per-user overlay on shared pool data: affinity + play counters."""

    __tablename__ = "user_track_stats"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    catalog_id: Mapped[str] = mapped_column(Text, primary_key=True)
    plays: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    completes: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    skips: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    affinity: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    last_played_at: Mapped[dt.datetime | None] = mapped_column(_TZ, nullable=True)


class QueueState(Base):
    """Current now-playing + upcoming queue for a user."""

    __tablename__ = "queue_state"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    now_playing: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    upcoming: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    updated_at: Mapped[dt.datetime] = mapped_column(
        _TZ, server_default=func.now(), onupdate=func.now()
    )


class QueueWrite(Base):
    """Idempotency ledger for queue writes (spec §12)."""

    __tablename__ = "queue_writes"

    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    applied_at: Mapped[dt.datetime] = mapped_column(_TZ, server_default=func.now())


class AgentRun(Base):
    """Audit + eval source: one row per orchestrator run."""

    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    trigger: Mapped[str] = mapped_column(Text)  # interactive | drift | nightly
    model: Mapped[str] = mapped_column(Text)
    tool_calls: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_estimate: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(_TZ, server_default=func.now())


__all__ = [
    "AgentRun",
    "Event",
    "ListenSession",
    "MusicToken",
    "Pool",
    "PoolTrack",
    "QueueState",
    "QueueWrite",
    "Rule",
    "Session",
    "User",
    "UserTrackStat",
]
