"""Application settings, loaded from the environment (and an optional ``.env``)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process-wide configuration.

    Only the settings needed by the Phase 1 scaffold are defined here; later
    phases (auth secrets, model config, Apple credentials) extend this.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Async SQLAlchemy URL (asyncpg driver).
    database_url: str = Field(
        default="postgresql+asyncpg://music:music@localhost:5432/music_agent",
        description="Async SQLAlchemy database URL (postgresql+asyncpg://...).",
    )

    # Echo SQL to logs; handy in local dev, off by default.
    db_echo: bool = False


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
