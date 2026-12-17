"""Glue between the API, the pure scheduler, and the shared queue writer.

Loads the data the engine needs (rules, pool candidates, history, recency window),
runs the deterministic plan, and persists it through the idempotent writer. This is
the one place the async DB world meets the sync, pure scheduler.
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_api.broker import QueueBroker
from music_agent_common.config import get_settings
from music_agent_common.db.models import QueueState
from music_agent_common.models.queue import QueueItem, QueueSnapshot
from music_agent_common.queue_writer import apply_queue_write, get_queue_snapshot
from music_agent_common.repositories import (
    get_active_rules,
    get_free_candidates,
    get_pool_candidates,
    record_pool_draws,
    resolve_listen_session,
)
from music_agent_common.scheduling import CandidateTrack, parse_rules
from music_agent_scheduler.engine import plan_queue


async def refill_queue(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    broker: QueueBroker | None = None,
    force: bool = False,
) -> QueueSnapshot:
    """Top the upcoming queue back up to target size when it runs low.

    Idempotent-safe and cheap when already full: returns the current snapshot
    without writing.
    """
    settings = get_settings()
    now = dt.datetime.now(dt.UTC)

    snapshot = await get_queue_snapshot(db, user_id)
    if not force and len(snapshot.upcoming) >= settings.queue_refill_threshold:
        return snapshot

    count = settings.queue_target_size - len(snapshot.upcoming)
    if count <= 0:
        return snapshot

    listen_session = await resolve_listen_session(db, user_id, now)
    parsed = parse_rules(await get_active_rules(db, user_id, now))

    # The now-playing track must not be re-queued, so keep it out of every
    # candidate list (the writer would reject it anyway, but that wastes a slot).
    now_playing_id = snapshot.now_playing.catalog_id if snapshot.now_playing else None

    def _without_now_playing(candidates: list[CandidateTrack]) -> list[CandidateTrack]:
        return [c for c in candidates if c.catalog_id != now_playing_id]

    # Pre-fetch everything the sync engine needs so it never touches the DB.
    pool_ids = {rule.pool_id for rule in parsed.slots}
    pools = {
        pid: _without_now_playing(await get_pool_candidates(db, user_id, pid)) for pid in pool_ids
    }
    free = _without_now_playing(
        await get_free_candidates(db, user_id, limit=settings.queue_target_size * 4)
    )

    planned, new_draws = plan_queue(
        start_position=listen_session.position_counter,
        count=count,
        rules=parsed,
        pool_provider=lambda pid: pools.get(pid, []),
        free_provider=lambda: free,
        recent_draws=dict(listen_session.recent_draws or {}),
    )
    if not planned:
        return snapshot

    items = [*snapshot.upcoming, *(
        QueueItem(catalog_id=p.catalog_id, selected_by=p.selected_by) for p in planned
    )]
    await apply_queue_write(
        db,
        user_id=user_id,
        items=items,
        reason="Scheduler kept the queue topped up.",
        request_id=uuid.uuid4(),
    )
    listen_session.position_counter += len(planned)
    await record_pool_draws(listen_session, new_draws)

    if broker is not None:
        await broker.publish(user_id, {"type": "queue_updated"})
    return await get_queue_snapshot(db, user_id)


async def set_now_playing(db: AsyncSession, user_id: uuid.UUID, catalog_id: str) -> None:
    """Promote a track to now-playing and remove it from the upcoming list."""
    qstate = await db.get(QueueState, user_id)
    items: list[dict[str, object]] = []
    selected_by = "external"
    reason = "advance"
    if qstate is not None and qstate.upcoming:
        reason = qstate.upcoming.get("reason", reason)
        for item in qstate.upcoming.get("items", []):
            if item["catalog_id"] == catalog_id:
                selected_by = str(item["selected_by"])
            else:
                items.append(item)

    now_playing = {
        "catalog_id": catalog_id,
        "selected_by": selected_by,
        "position_s": 0,
        "track": None,
    }
    upcoming = {"reason": reason, "items": items}
    if qstate is None:
        db.add(QueueState(user_id=user_id, now_playing=now_playing, upcoming=upcoming))
    else:
        qstate.now_playing = now_playing
        qstate.upcoming = upcoming
    # Flush so the subsequent refill sees now-playing (session autoflush is off).
    await db.flush()
