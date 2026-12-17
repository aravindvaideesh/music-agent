"""Data-access helpers shared by the API scheduling glue and the scheduler.

These translate rows into the ``common.scheduling`` value types so the scheduler
core stays pure and DB-agnostic.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_common.config import get_settings
from music_agent_common.db.models import (
    Event,
    ListenSession,
    PoolTrack,
    Rule,
    UserTrackStat,
)
from music_agent_common.models.events import EventType
from music_agent_common.scheduling import CandidateTrack


def _candidate(
    catalog_id: str,
    affinity: float | Decimal | None,
    global_rank: int | None,
    metadata: dict[str, Any] | None,
) -> CandidateTrack:
    meta = metadata or {}
    moods = meta.get("mood_tags") or []
    return CandidateTrack(
        catalog_id=catalog_id,
        affinity=float(affinity) if affinity is not None else None,
        global_rank=global_rank,
        tempo_class=meta.get("tempo_class"),
        mood_tags=frozenset(moods),
        era=meta.get("era"),
        language=meta.get("language"),
    )


async def get_active_rules(
    session: AsyncSession, user_id: uuid.UUID, now: dt.datetime
) -> Sequence[Rule]:
    """Active = not deactivated and not TTL-expired."""
    stmt = select(Rule).where(
        Rule.user_id == user_id,
        Rule.deactivated_at.is_(None),
        (Rule.ttl_expires_at.is_(None)) | (Rule.ttl_expires_at > now),
    )
    return (await session.scalars(stmt)).all()


async def get_pool_candidates(
    session: AsyncSession, user_id: uuid.UUID, pool_id: str
) -> list[CandidateTrack]:
    """Pool tracks ranked by this user's affinity, falling back to global rank."""
    stmt = (
        select(
            PoolTrack.catalog_id,
            UserTrackStat.affinity,
            PoolTrack.global_rank,
            PoolTrack.track_metadata,
        )
        .outerjoin(
            UserTrackStat,
            and_(
                UserTrackStat.catalog_id == PoolTrack.catalog_id,
                UserTrackStat.user_id == user_id,
            ),
        )
        .where(PoolTrack.pool_id == pool_id)
        .order_by(
            UserTrackStat.affinity.desc().nulls_last(),
            PoolTrack.global_rank.asc().nulls_last(),
        )
    )
    rows = (await session.execute(stmt)).all()
    return [_candidate(cid, aff, rank, meta) for cid, aff, rank, meta in rows]


async def get_free_candidates(
    session: AsyncSession, user_id: uuid.UUID, limit: int
) -> list[CandidateTrack]:
    """Candidate set for a free slot: this user's tracks ranked by affinity.

    A fuller nearest-neighbor model comes later; for now affinity ordering over
    known tracks is the deterministic candidate source.
    """
    stmt = (
        select(UserTrackStat.catalog_id, UserTrackStat.affinity)
        .where(UserTrackStat.user_id == user_id)
        .order_by(UserTrackStat.affinity.desc().nulls_last())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    catalog_ids = [cid for cid, _ in rows]
    metadata = await _metadata_for(session, catalog_ids)
    return [
        _candidate(cid, aff, metadata.get(cid, (None, None))[1], metadata.get(cid, (None, None))[0])
        for cid, aff in rows
    ]


async def _metadata_for(
    session: AsyncSession, catalog_ids: list[str]
) -> dict[str, tuple[dict[str, Any] | None, int | None]]:
    """Best-effort attributes/global_rank for tracks that live in some pool."""
    if not catalog_ids:
        return {}
    stmt = select(PoolTrack.catalog_id, PoolTrack.track_metadata, PoolTrack.global_rank).where(
        PoolTrack.catalog_id.in_(catalog_ids)
    )
    out: dict[str, tuple[dict[str, Any] | None, int | None]] = {}
    for cid, meta, rank in (await session.execute(stmt)).all():
        out.setdefault(cid, (meta, rank))
    return out


async def resolve_listen_session(
    session: AsyncSession, user_id: uuid.UUID, at: dt.datetime
) -> ListenSession:
    """Return the active listen session, starting a fresh one after idle timeout.

    A gap longer than ``listen_session_idle_hours`` since the last event resets the
    session and its position counter (spec §7).
    """
    idle = dt.timedelta(hours=get_settings().listen_session_idle_hours)
    latest = await session.scalar(
        select(ListenSession)
        .where(ListenSession.user_id == user_id)
        .order_by(ListenSession.started_at.desc())
        .limit(1)
    )
    last_event_at = await session.scalar(
        select(func.max(Event.occurred_at)).where(Event.user_id == user_id)
    )
    inactive = last_event_at is None or (at - last_event_at) > idle
    if latest is None or inactive:
        fresh = ListenSession(user_id=user_id, position_counter=0, recent_draws={})
        session.add(fresh)
        await session.flush()
        return fresh
    return latest


async def apply_event_to_stats(session: AsyncSession, user_id: uuid.UUID, event: Event) -> None:
    """Update per-user track counters + affinity for one ingested event."""
    inc = {
        EventType.TRACK_STARTED: ("plays", None),
        EventType.TRACK_COMPLETED: ("completes", event.occurred_at),
        EventType.TRACK_SKIPPED: ("skips", None),
    }
    column, played_at = inc[EventType(event.type)]

    stat = await session.get(UserTrackStat, (user_id, event.catalog_id))
    if stat is None:
        stat = UserTrackStat(
            user_id=user_id, catalog_id=event.catalog_id, plays=0, completes=0, skips=0
        )
        session.add(stat)
    setattr(stat, column, getattr(stat, column) + 1)
    if played_at is not None or event.type == EventType.TRACK_STARTED:
        stat.last_played_at = event.occurred_at
    # Laplace-smoothed completion rate in [0, 1].
    stat.affinity = Decimal(stat.completes + 1) / Decimal(stat.plays + 2)


async def record_pool_draws(
    listen_session: ListenSession, draws: dict[str, list[str]]
) -> None:
    """Append newly drawn catalog ids to the per-pool recency window."""
    window = get_settings().recency_window
    recent: dict[str, list[str]] = dict(listen_session.recent_draws or {})
    for pool_id, catalog_ids in draws.items():
        merged = [*recent.get(pool_id, []), *catalog_ids]
        recent[pool_id] = merged[-window:]
    listen_session.recent_draws = recent
