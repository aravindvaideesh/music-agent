"""In-process pub/sub for queue-update pushes over SSE.

Single-process Phase 1 implementation: subscribers are asyncio queues held in
memory. A multi-process deployment would swap this for Postgres LISTEN/NOTIFY or
Redis behind the same interface.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any


class QueueBroker:
    def __init__(self) -> None:
        self._subscribers: dict[uuid.UUID, set[asyncio.Queue[dict[str, Any]]]] = {}

    def subscribe(self, user_id: uuid.UUID) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        self._subscribers.setdefault(user_id, set()).add(queue)
        return queue

    def unsubscribe(self, user_id: uuid.UUID, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(user_id)
        if subs is None:
            return
        subs.discard(queue)
        if not subs:
            self._subscribers.pop(user_id, None)

    async def publish(self, user_id: uuid.UUID, event: dict[str, Any]) -> None:
        for queue in self._subscribers.get(user_id, set()):
            # Drop the event for a subscriber that has fallen too far behind rather
            # than block the publisher.
            if not queue.full():
                queue.put_nowait(event)
