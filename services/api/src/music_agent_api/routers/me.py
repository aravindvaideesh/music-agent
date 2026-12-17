"""User profile side: store the Apple Music user token, encrypted at rest."""

from __future__ import annotations

from fastapi import APIRouter, status

from music_agent_api.deps import CurrentUser, DbSession
from music_agent_api.schemas import MusicTokenRequest
from music_agent_common.crypto import encrypt
from music_agent_common.db.models import MusicToken

router = APIRouter(prefix="/me", tags=["me"])


@router.put("/music-token", status_code=status.HTTP_204_NO_CONTENT)
async def put_music_token(body: MusicTokenRequest, user_id: CurrentUser, db: DbSession) -> None:
    ciphertext = encrypt(body.token.encode("utf-8"))
    existing = await db.get(MusicToken, user_id)
    if existing is None:
        db.add(MusicToken(user_id=user_id, encrypted_token=ciphertext))
    else:
        existing.encrypted_token = ciphertext
