"""Queue snapshot and the SSE push stream."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from music_agent_api.deps import Broker, CurrentUser, DbSession
from music_agent_common.models.queue import QueueSnapshot
from music_agent_common.queue_writer import get_queue_snapshot

router = APIRouter(tags=["queue"])

# Heartbeat cadence so proxies don't drop an idle SSE connection.
_KEEPALIVE_S = 15


@router.get("/queue", response_model=QueueSnapshot)
async def get_queue(user_id: CurrentUser, db: DbSession) -> QueueSnapshot:
    return await get_queue_snapshot(db, user_id)


@router.get("/queue/stream")
async def stream_queue(
    request: Request, user_id: CurrentUser, broker: Broker
) -> EventSourceResponse:
    """Server-Sent Events: emits a ``queue_updated`` event on every queue write."""
    subscription = broker.subscribe(user_id)

    async def events() -> AsyncIterator[dict[str, str]]:
        try:
            while not await request.is_disconnected():
                try:
                    event = await asyncio.wait_for(subscription.get(), timeout=_KEEPALIVE_S)
                    yield {"event": event.get("type", "message"), "data": json.dumps(event)}
                except TimeoutError:
                    yield {"event": "ping", "data": "{}"}
        finally:
            broker.unsubscribe(user_id, subscription)

    return EventSourceResponse(events())
