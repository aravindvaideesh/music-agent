"""End-to-end API test: register -> ingest -> scheduler fills the queue (needs a DB).

This is the Phase 1 acceptance path exercised through the real HTTP surface: the
two slot rules place pools on the correct positions and the queue comes back
filled with a now-playing track set.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_common.db.models import Pool, PoolTrack, Rule, UserTrackStat


async def _seed_pool(db: AsyncSession, pool_id: str, prefix: str, n: int) -> None:
    db.add(Pool(pool_id=pool_id, display_name=pool_id, description=""))
    for k in range(1, n + 1):
        db.add(
            PoolTrack(
                pool_id=pool_id, catalog_id=f"{prefix}{k}", track_metadata={}, global_rank=k
            )
        )


def _slot_rule(user_id: uuid.UUID, every: int, pool_id: str, priority: int) -> Rule:
    return Rule(
        user_id=user_id,
        type="slot",
        spec={"every": every, "pool_id": pool_id},
        priority=priority,
        scope="persistent",
        created_by="user_command",
    )


async def test_register_ingest_and_schedule(
    client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    # 1. Register -> opaque token.
    resp = await client.post("/auth/register", json={"apple_storefront": "us", "timezone": "UTC"})
    assert resp.status_code == 201
    token = resp.json()["token"]
    user_id = uuid.UUID(resp.json()["user_id"])
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Seed pools, the two slot rules, and some free-slot history for this user.
    await _seed_pool(db_session, "rahman", "R", 10)
    await _seed_pool(db_session, "ilaiyaraaja", "I", 10)
    db_session.add(_slot_rule(user_id, every=3, pool_id="rahman", priority=5))
    db_session.add(_slot_rule(user_id, every=5, pool_id="ilaiyaraaja", priority=10))
    for k in range(1, 6):
        db_session.add(
            UserTrackStat(
                user_id=user_id,
                catalog_id=f"F{k}",
                plays=5,
                completes=4,
                skips=0,
                affinity=Decimal("0.80"),
            )
        )
    await db_session.commit()

    # 3. A start event triggers now-playing + a queue refill.
    now = dt.datetime.now(dt.UTC).isoformat()
    resp = await client.post(
        "/events",
        headers=headers,
        json={"events": [{"catalog_id": "boot", "type": "track_started", "occurred_at": now}]},
    )
    assert resp.status_code == 202
    upcoming = resp.json()["queue"]["upcoming"]

    # Five upcoming slots (positions 1..5). Pool placement by position:
    assert len(upcoming) == 5
    assert upcoming[2]["selected_by"] == "slot_rule:rahman"  # position 3
    assert upcoming[4]["selected_by"] == "slot_rule:ilaiyaraaja"  # position 5
    assert upcoming[0]["selected_by"] == "free_slot:scorer"  # position 1

    # 4. Snapshot reflects the now-playing track.
    resp = await client.get("/queue", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["now_playing"]["catalog_id"] == "boot"


async def test_now_playing_is_not_requeued(client: httpx.AsyncClient) -> None:
    # With no rules/pools and the only history being the now-playing track, the
    # scheduler must place nothing (the now-playing track is not a candidate), so
    # the position counter must not advance.
    resp = await client.post("/auth/register", json={"apple_storefront": "us", "timezone": "UTC"})
    token = resp.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    now = dt.datetime.now(dt.UTC).isoformat()
    await client.post(
        "/events",
        headers=headers,
        json={"events": [{"catalog_id": "solo", "type": "track_started", "occurred_at": now}]},
    )
    snapshot = (await client.get("/queue", headers=headers)).json()
    assert snapshot["now_playing"]["catalog_id"] == "solo"
    assert snapshot["upcoming"] == []
    assert snapshot["session_position"] == 0


async def test_unauthenticated_requests_are_rejected(client: httpx.AsyncClient) -> None:
    assert (await client.get("/queue")).status_code == 401
    assert (await client.get("/queue", headers={"Authorization": "Bearer nope"})).status_code == 401
