"""Idempotency and guard behavior of the shared queue writer (needs a DB)."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_common.db.models import QueueState, User
from music_agent_common.models.queue import QueueItem
from music_agent_common.queue_writer import apply_queue_write, get_queue_snapshot


async def _new_user(db: AsyncSession) -> uuid.UUID:
    user = User(apple_storefront="us", timezone="UTC")
    db.add(user)
    await db.flush()
    return user.id


def _items(*catalog_ids: str) -> list[QueueItem]:
    return [QueueItem(catalog_id=c, selected_by="test") for c in catalog_ids]


async def test_repeated_request_id_is_idempotent(db_session: AsyncSession) -> None:
    user_id = await _new_user(db_session)
    request_id = uuid.uuid4()

    first = await apply_queue_write(
        db_session, user_id=user_id, items=_items("a", "b"), reason="r", request_id=request_id
    )
    assert first.applied and not first.idempotent_replay
    assert [i.catalog_id for i in first.queued] == ["a", "b"]

    # Same request_id, different payload -> must NOT apply; replays the first write.
    second = await apply_queue_write(
        db_session, user_id=user_id, items=_items("x", "y"), reason="r", request_id=request_id
    )
    assert second.idempotent_replay and not second.applied
    assert [i.catalog_id for i in second.queued] == ["a", "b"]


async def test_distinct_request_id_rewrites(db_session: AsyncSession) -> None:
    user_id = await _new_user(db_session)
    await apply_queue_write(
        db_session, user_id=user_id, items=_items("a"), reason="r", request_id=uuid.uuid4()
    )
    await apply_queue_write(
        db_session, user_id=user_id, items=_items("c"), reason="r", request_id=uuid.uuid4()
    )
    snapshot = await get_queue_snapshot(db_session, user_id)
    assert [i.catalog_id for i in snapshot.upcoming] == ["c"]


async def test_rejects_now_playing_and_duplicates(db_session: AsyncSession) -> None:
    user_id = await _new_user(db_session)
    db_session.add(
        QueueState(
            user_id=user_id,
            now_playing={"catalog_id": "np", "selected_by": "x", "position_s": 0, "track": None},
        )
    )
    await db_session.flush()

    result = await apply_queue_write(
        db_session,
        user_id=user_id,
        items=_items("np", "a", "a"),
        reason="r",
        request_id=uuid.uuid4(),
    )
    reasons = {r.catalog_id: r.why for r in result.rejected}
    assert reasons["np"] == "is_now_playing"
    assert reasons["a"] == "duplicate"
    assert [i.catalog_id for i in result.queued] == ["a"]


async def test_caps_at_max_items(db_session: AsyncSession) -> None:
    user_id = await _new_user(db_session)
    result = await apply_queue_write(
        db_session,
        user_id=user_id,
        items=_items(*(f"t{k}" for k in range(8))),
        reason="r",
        request_id=uuid.uuid4(),
        max_items=5,
    )
    assert len(result.queued) == 5
    assert all(r.why == "queue_full" for r in result.rejected)
