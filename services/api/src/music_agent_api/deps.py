"""FastAPI dependencies: per-request DB session, auth, and the broker."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_api.broker import QueueBroker
from music_agent_common.db.models import Session as SessionRow
from music_agent_common.db.session import get_session
from music_agent_common.security import hash_token


async def get_db() -> AsyncIterator[AsyncSession]:
    """Yield a request-scoped session (committed on success, rolled back on error)."""
    async with get_session() as session:
        yield session


DbSession = Annotated[AsyncSession, Depends(get_db)]


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header (expected 'Bearer <token>').",
        )
    return authorization.split(" ", 1)[1].strip()


async def current_user_id(
    db: DbSession,
    authorization: Annotated[str | None, Header()] = None,
) -> uuid.UUID:
    """Resolve the opaque bearer token to a user id (identity binds server-side)."""
    token = _bearer_token(authorization)
    now = dt.datetime.now(dt.UTC)
    row = await db.scalar(
        select(SessionRow).where(
            SessionRow.token_hash == hash_token(token),
            SessionRow.expires_at > now,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session token."
        )
    return row.user_id


CurrentUser = Annotated[uuid.UUID, Depends(current_user_id)]


def get_broker(request: Request) -> QueueBroker:
    broker: QueueBroker = request.app.state.broker
    return broker


Broker = Annotated[QueueBroker, Depends(get_broker)]
