"""The single, idempotent queue writer.

Both the deterministic scheduler (Phase 1) and queue-mcp's ``set_next_tracks``
(Phase 2) write the upcoming queue through :func:`apply_queue_write`. Centralizing
it here guarantees the invariants hold no matter who calls:

- **Idempotent** — a repeated ``request_id`` is a no-op that replays the result.
- **Never touches now-playing** — only the upcoming list is replaced.
- **Guarded** — duplicates, the now-playing track, and (optionally) tracks not
  playable in the user's storefront are rejected, and the queue is capped.

Rate-limiting per session is a queue-mcp concern (model-facing) and is added in
Phase 2; the scheduler is not rate-limited.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_common.config import get_settings
from music_agent_common.db.models import ListenSession, QueueState, QueueWrite
from music_agent_common.models.queue import (
    NowPlaying,
    QueueItem,
    QueueSnapshot,
    QueueWriteResult,
    RejectedTrack,
)


async def _latest_position(session: AsyncSession, user_id: uuid.UUID) -> int:
    stmt = (
        select(ListenSession.position_counter)
        .where(ListenSession.user_id == user_id)
        .order_by(ListenSession.started_at.desc())
        .limit(1)
    )
    return (await session.scalar(stmt)) or 0


async def get_queue_snapshot(session: AsyncSession, user_id: uuid.UUID) -> QueueSnapshot:
    """Read the current now-playing + upcoming queue for a user."""
    qstate = await session.get(QueueState, user_id)
    now_playing: NowPlaying | None = None
    upcoming: list[QueueItem] = []
    if qstate is not None:
        if qstate.now_playing:
            now_playing = NowPlaying.model_validate(qstate.now_playing)
        if qstate.upcoming and qstate.upcoming.get("items"):
            upcoming = [QueueItem.model_validate(i) for i in qstate.upcoming["items"]]
    position = await _latest_position(session, user_id)
    return QueueSnapshot(now_playing=now_playing, upcoming=upcoming, session_position=position)


async def apply_queue_write(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    items: Sequence[QueueItem],
    reason: str,
    request_id: uuid.UUID,
    playable_catalog_ids: set[str] | None = None,
    max_items: int | None = None,
) -> QueueWriteResult:
    """Replace the upcoming queue, idempotently and with server-side guards.

    ``playable_catalog_ids`` limits accepted tracks to those known playable in the
    user's storefront; pass ``None`` to skip that check (Phase 1 default, until the
    catalog playability source is wired in).
    """
    max_items = max_items or get_settings().queue_target_size

    # Idempotency ledger: insert the request_id; a conflict means we've already
    # applied this decision, so replay the current queue without re-writing.
    # RETURNING yields a row only on a real insert, so no row => replay.
    ins = (
        pg_insert(QueueWrite)
        .values(request_id=request_id, user_id=user_id)
        .on_conflict_do_nothing(index_elements=["request_id"])
        .returning(QueueWrite.request_id)
    )
    inserted = (await session.execute(ins)).first()
    if inserted is None:
        snapshot = await get_queue_snapshot(session, user_id)
        return QueueWriteResult(
            queued=snapshot.upcoming, rejected=[], applied=False, idempotent_replay=True
        )

    qstate = await session.get(QueueState, user_id)
    now_playing_id: str | None = None
    if qstate is not None and qstate.now_playing:
        now_playing_id = qstate.now_playing.get("catalog_id")

    accepted: list[QueueItem] = []
    rejected: list[RejectedTrack] = []
    seen: set[str] = set()
    for item in items:
        cid = item.catalog_id
        if cid == now_playing_id:
            rejected.append(RejectedTrack(catalog_id=cid, why="is_now_playing"))
        elif cid in seen:
            rejected.append(RejectedTrack(catalog_id=cid, why="duplicate"))
        elif playable_catalog_ids is not None and cid not in playable_catalog_ids:
            rejected.append(RejectedTrack(catalog_id=cid, why="not_playable_in_region"))
        elif len(accepted) >= max_items:
            rejected.append(RejectedTrack(catalog_id=cid, why="queue_full"))
        else:
            seen.add(cid)
            accepted.append(item)

    upcoming_json = {"reason": reason, "items": [i.model_dump(mode="json") for i in accepted]}
    if qstate is None:
        session.add(QueueState(user_id=user_id, upcoming=upcoming_json))
    else:
        qstate.upcoming = upcoming_json
    # Flush so a later read (e.g. an idempotent replay) sees this write, since the
    # session runs with autoflush disabled.
    await session.flush()

    return QueueWriteResult(queued=accepted, rejected=rejected)
