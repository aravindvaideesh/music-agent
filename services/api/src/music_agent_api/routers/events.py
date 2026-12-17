"""Batch event ingest from the iOS client, then keep the queue topped up."""

from __future__ import annotations

from fastapi import APIRouter, status

from music_agent_api.deps import Broker, CurrentUser, DbSession
from music_agent_api.scheduling import refill_queue, set_now_playing
from music_agent_api.schemas import EventsRequest, EventsResponse
from music_agent_common.db.models import Event as EventRow
from music_agent_common.models.events import EventType
from music_agent_common.repositories import apply_event_to_stats

router = APIRouter(tags=["events"])


@router.post("/events", response_model=EventsResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_events(
    body: EventsRequest, user_id: CurrentUser, db: DbSession, broker: Broker
) -> EventsResponse:
    for event in body.events:
        row = EventRow(
            user_id=user_id,
            catalog_id=event.catalog_id,
            type=event.type.value,
            position_s=event.position_s,
            context=event.context,
            occurred_at=event.occurred_at,
        )
        db.add(row)
        await db.flush()
        await apply_event_to_stats(db, user_id, row)
        if event.type is EventType.TRACK_STARTED:
            await set_now_playing(db, user_id, event.catalog_id)

    snapshot = await refill_queue(db, user_id, broker=broker)
    return EventsResponse(ingested=len(body.events), queue=snapshot)
