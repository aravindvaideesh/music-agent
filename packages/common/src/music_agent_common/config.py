"""Application settings, loaded from the environment (and an optional ``.env``)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process-wide configuration.

    Later phases (model config, richer Apple credentials) extend this.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Database ---------------------------------------------------------
    database_url: str = Field(
        default="postgresql+asyncpg://music:music@localhost:5432/music_agent",
        description="Async SQLAlchemy database URL (postgresql+asyncpg://...).",
    )
    db_echo: bool = False

    # --- Sessions / auth --------------------------------------------------
    session_ttl_hours: int = Field(default=24 * 30, description="Opaque session token lifetime.")

    # --- Music-token encryption (Fernet) ---------------------------------
    # urlsafe-base64 32-byte key. If unset, encryption/decryption raise — the
    # PUT /me/music-token path requires it to be configured.
    music_token_fernet_key: str | None = None

    # --- Scheduler tuning -------------------------------------------------
    listen_session_idle_hours: int = Field(
        default=4, description="Idle gap that resets a listen session and its position counter."
    )
    recency_window: int = Field(
        default=50, description="Per-pool decay window: draws to exclude as recently played."
    )
    queue_target_size: int = Field(
        default=5, description="Upcoming-queue length the scheduler fills to (queue-mcp max)."
    )
    queue_refill_threshold: int = Field(
        default=3, description="Refill when upcoming drops below this many tracks."
    )

    # --- Apple Music Catalog API -----------------------------------------
    apple_default_storefront: str = "us"
    # Either supply a pre-minted developer token, or the pieces to mint one.
    apple_developer_token: str | None = None
    apple_team_id: str | None = None
    apple_key_id: str | None = None
    # PEM contents of the MusicKit .p8 private key (ES256).
    apple_private_key: str | None = None


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
