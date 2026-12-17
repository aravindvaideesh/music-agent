"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from music_agent_api.broker import QueueBroker
from music_agent_api.routers import auth, events, me, queue, rules


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Single in-process broker for SSE fan-out; see broker.py for scale-out notes.
    app.state.broker = QueueBroker()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Music Agent API", version="0.1.0", lifespan=lifespan)

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(me.router)
    app.include_router(events.router)
    app.include_router(queue.router)
    app.include_router(rules.router)
    return app


app = create_app()
