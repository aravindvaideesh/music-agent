"""Pool builder — populate ``pools`` / ``pool_tracks`` from the Apple catalog.

For each configured artist: search by name variants and traverse
artist -> albums -> tracks, keep tracks whose ``composerName`` matches (when Apple
provides one), dedupe across compilations by ISRC, and upsert with a
popularity-ordered ``global_rank``.

Mood/tempo attributes are NOT set here — they're derived later by the mood tagger
(Phase 4). Metadata stored here is the raw catalog fields.

Run: ``python -m music_agent_jobs.pool_builder`` (needs Apple credentials in env).
"""

from __future__ import annotations

import asyncio
import json
import unicodedata
from dataclasses import dataclass
from importlib import resources
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from music_agent_common.apple import AppleMusicClient
from music_agent_common.db.models import Pool, PoolTrack
from music_agent_common.db.session import get_session


@dataclass(frozen=True)
class PoolConfig:
    pool_id: str
    display_name: str
    description: str
    name_variants: list[str]
    composer_names: list[str]


def load_pool_configs() -> dict[str, PoolConfig]:
    """Load the name-variant / composer config that lives outside the code."""
    raw = json.loads(resources.files("music_agent_jobs").joinpath("pools.json").read_text("utf-8"))
    return {
        pool_id: PoolConfig(pool_id=pool_id, **fields) for pool_id, fields in raw.items()
    }


def _normalize(text: str) -> str:
    """Casefold and strip accents/punctuation for tolerant name matching."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    return "".join(c for c in ascii_only.casefold() if c.isalnum() or c.isspace()).strip()


def composer_matches(composer: str, accepted: list[str]) -> bool:
    """True when Apple's ``composerName`` corresponds to one of the accepted names."""
    norm = _normalize(composer)
    return any(_normalize(name) in norm for name in accepted)


def _year(release_date: str | None) -> int | None:
    if release_date and len(release_date) >= 4 and release_date[:4].isdigit():
        return int(release_date[:4])
    return None


def track_metadata(attributes: dict[str, Any]) -> dict[str, Any]:
    """Project raw Apple song attributes into the metadata we persist."""
    duration_ms = attributes.get("durationInMillis")
    return {
        "title": attributes.get("name"),
        "album": attributes.get("albumName"),
        "primary_artist": attributes.get("artistName"),
        "composer": attributes.get("composerName"),
        "year": _year(attributes.get("releaseDate")),
        "duration_s": round(duration_ms / 1000) if duration_ms else None,
        "genres": attributes.get("genreNames"),
        "isrc": attributes.get("isrc"),
    }


class _Collector:
    """Accumulates unique, composer-matched tracks in popularity order."""

    def __init__(self, config: PoolConfig) -> None:
        self._config = config
        self._by_id: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._seen_isrc: set[str] = set()

    def consider(self, song: dict[str, Any]) -> None:
        catalog_id = song.get("id")
        attributes = song.get("attributes")
        if not catalog_id or attributes is None or catalog_id in self._by_id:
            return
        composer = attributes.get("composerName")
        if composer and not composer_matches(composer, self._config.composer_names):
            return
        isrc = attributes.get("isrc")
        if isrc:
            if isrc in self._seen_isrc:
                return
            self._seen_isrc.add(isrc)
        self._by_id[catalog_id] = attributes
        self._order.append(catalog_id)

    @property
    def ordered(self) -> list[tuple[str, dict[str, Any]]]:
        return [(cid, self._by_id[cid]) for cid in self._order]


async def _upsert_pool(session: AsyncSession, config: PoolConfig) -> None:
    stmt = pg_insert(Pool).values(
        pool_id=config.pool_id,
        display_name=config.display_name,
        description=config.description,
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["pool_id"],
            set_={
                "display_name": stmt.excluded.display_name,
                "description": stmt.excluded.description,
            },
        )
    )


async def _upsert_pool_track(
    session: AsyncSession, pool_id: str, catalog_id: str, metadata: dict[str, Any], rank: int
) -> None:
    stmt = pg_insert(PoolTrack).values(
        pool_id=pool_id, catalog_id=catalog_id, track_metadata=metadata, global_rank=rank
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["pool_id", "catalog_id"],
            set_={"metadata": stmt.excluded.metadata, "global_rank": stmt.excluded.global_rank},
        )
    )


async def build_pool(session: AsyncSession, client: AppleMusicClient, config: PoolConfig) -> int:
    """Build one pool; returns the number of tracks upserted."""
    collector = _Collector(config)

    for variant in config.name_variants:
        for song in await client.search_songs(variant, limit=25):
            collector.consider(song)

    for variant in config.name_variants:
        for artist in await client.search_artists(variant, limit=3):
            for album in await client.get_artist_albums(artist["id"]):
                for song in await client.get_album_tracks(album["id"]):
                    collector.consider(song)

    await _upsert_pool(session, config)
    for rank, (catalog_id, attributes) in enumerate(collector.ordered):
        await _upsert_pool_track(
            session, config.pool_id, catalog_id, track_metadata(attributes), rank
        )
    return len(collector.ordered)


async def build_all(pool_ids: list[str] | None = None) -> dict[str, int]:
    """Build the requested pools (all configured by default)."""
    configs = load_pool_configs()
    targets = pool_ids or list(configs)
    counts: dict[str, int] = {}
    async with get_session() as session, AppleMusicClient() as client:
        for pool_id in targets:
            counts[pool_id] = await build_pool(session, client, configs[pool_id])
    return counts


def main() -> None:
    results = asyncio.run(build_all())
    for pool_id, count in results.items():
        print(f"{pool_id}: {count} tracks")


if __name__ == "__main__":
    main()
