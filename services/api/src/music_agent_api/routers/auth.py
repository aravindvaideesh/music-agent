"""Registration and login — issue opaque session tokens.

Phase 1 identity model: registration creates a user and mints a token; login
re-issues a token for an existing user id. There is no password (Apple owns the
real identity via MusicKit); tokens are the bearer credential.
"""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, HTTPException, status

from music_agent_api.deps import DbSession
from music_agent_api.schemas import LoginRequest, RegisterRequest, TokenResponse
from music_agent_common.config import get_settings
from music_agent_common.db.models import Session as SessionRow
from music_agent_common.db.models import User
from music_agent_common.security import generate_token, hash_token

router = APIRouter(prefix="/auth", tags=["auth"])


async def _mint_session(db: DbSession, user_id: uuid.UUID) -> TokenResponse:
    token = generate_token()
    expires_at = dt.datetime.now(dt.UTC) + dt.timedelta(hours=get_settings().session_ttl_hours)
    db.add(SessionRow(token_hash=hash_token(token), user_id=user_id, expires_at=expires_at))
    return TokenResponse(token=token, user_id=user_id, expires_at=expires_at)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: DbSession) -> TokenResponse:
    user = User(apple_storefront=body.apple_storefront, timezone=body.timezone)
    db.add(user)
    await db.flush()
    return await _mint_session(db, user.id)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: DbSession) -> TokenResponse:
    user = await db.get(User, body.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown user.")
    return await _mint_session(db, user.id)
