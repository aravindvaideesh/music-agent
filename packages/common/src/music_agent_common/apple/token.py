"""MusicKit developer token (ES256 JWT).

Either a pre-minted token is supplied via settings, or one is minted from the
team id, key id, and the ``.p8`` private key. Catalog reads only need the
developer token; the user token is separate and per-user.
"""

from __future__ import annotations

import time

import jwt

from music_agent_common.config import get_settings

# Apple caps developer tokens at 6 months; we mint short-lived ones per run.
_TTL_SECONDS = 60 * 60 * 12


class AppleAuthNotConfiguredError(RuntimeError):
    """Raised when neither a developer token nor minting credentials are set."""


def developer_token() -> str:
    """Return a MusicKit developer token, minting one if credentials allow."""
    settings = get_settings()
    if settings.apple_developer_token:
        return settings.apple_developer_token

    if not (settings.apple_team_id and settings.apple_key_id and settings.apple_private_key):
        raise AppleAuthNotConfiguredError(
            "Set APPLE_DEVELOPER_TOKEN, or APPLE_TEAM_ID + APPLE_KEY_ID + "
            "APPLE_PRIVATE_KEY (the .p8 contents) to mint one."
        )

    issued_at = int(time.time())
    return jwt.encode(
        {"iss": settings.apple_team_id, "iat": issued_at, "exp": issued_at + _TTL_SECONDS},
        settings.apple_private_key,
        algorithm="ES256",
        headers={"alg": "ES256", "kid": settings.apple_key_id},
    )
