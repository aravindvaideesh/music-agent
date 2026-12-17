"""Repository behavior that the scheduler depends on (needs a DB)."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_common.db.models import Event as EventRow
from music_agent_common.db.models import Rule, User, UserTrackStat
from music_agent_common.repositories import apply_event_to_stats, get_active_rules


async def _new_user(db: AsyncSession) -> uuid.UUID:
    user = User(apple_storefront="us", timezone="UTC")
    db.add(user)
    await db.flush()
    return user.id


def _rule(user_id: uuid.UUID, **overrides: object) -> Rule:
    base: dict[str, object] = {
        "user_id": user_id,
        "type": "slot",
        "spec": {"every": 3, "pool_id": "rahman"},
        "priority": 0,
        "scope": "persistent",
        "created_by": "user_command",
    }
    base.update(overrides)
    return Rule(**base)


async def test_get_active_rules_excludes_expired_and_deactivated(db_session: AsyncSession) -> None:
    user_id = await _new_user(db_session)
    now = dt.datetime.now(dt.UTC)

    active = _rule(user_id)
    future = _rule(user_id, scope="session", ttl_expires_at=now + dt.timedelta(hours=1))
    expired = _rule(user_id, scope="session", ttl_expires_at=now - dt.timedelta(hours=1))
    deactivated = _rule(user_id, deactivated_at=now)
    db_session.add_all([active, future, expired, deactivated])
    await db_session.flush()

    active_ids = {r.id for r in await get_active_rules(db_session, user_id, now)}
    assert active.id in active_ids
    assert future.id in active_ids
    assert expired.id not in active_ids
    assert deactivated.id not in active_ids


async def test_apply_event_to_stats_tracks_affinity(db_session: AsyncSession) -> None:
    user_id = await _new_user(db_session)
    now = dt.datetime.now(dt.UTC)

    for event_type in ("track_started", "track_completed"):
        row = EventRow(user_id=user_id, catalog_id="x", type=event_type, occurred_at=now)
        db_session.add(row)
        await db_session.flush()
        await apply_event_to_stats(db_session, user_id, row)

    stat = await db_session.get(UserTrackStat, (user_id, "x"))
    assert stat is not None
    assert stat.plays == 1
    assert stat.completes == 1
    # Laplace-smoothed completion rate: (completes + 1) / (plays + 2) = 2/3.
    assert stat.affinity is not None
    assert abs(float(stat.affinity) - 2 / 3) < 1e-9
