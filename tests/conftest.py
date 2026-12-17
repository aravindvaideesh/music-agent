"""Pytest fixtures.

Pure tests need nothing here. DB-backed tests request ``db_session`` (or
``client``); those fixtures create the schema, wipe it for isolation, and skip
cleanly if no database is reachable (so ``pytest`` still runs the pure suite in a
bare container).
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from music_agent_api.app import create_app
from music_agent_api.broker import QueueBroker
from music_agent_common.db.base import Base
from music_agent_common.db.session import get_engine, get_sessionmaker

_ALL_TABLES = ", ".join(Base.metadata.tables)


async def _reset(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {_ALL_TABLES} RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    # Each test runs on its own event loop, so build a fresh engine bound to it
    # (the module-level engine is lru-cached and would leak across loops).
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    engine = get_engine()
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception as exc:  # noqa: BLE001 — any connect failure means "no DB here"
        pytest.skip(f"database not available: {exc}")
    await _reset(engine)
    yield engine
    await engine.dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()


@pytest_asyncio.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client(db_engine: AsyncEngine) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    # ASGITransport does not run lifespan events, so wire the broker directly.
    app.state.broker = QueueBroker()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client
