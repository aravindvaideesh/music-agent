"""Pure tests for the pool-builder helpers (no Apple API, no DB)."""

from __future__ import annotations

from music_agent_jobs.pool_builder import (
    PoolConfig,
    _Collector,
    composer_matches,
    load_pool_configs,
    track_metadata,
)

CONFIG = PoolConfig(
    pool_id="rahman",
    display_name="A. R. Rahman",
    description="",
    name_variants=["A. R. Rahman"],
    composer_names=["a. r. rahman", "ar rahman"],
)


def test_configs_load_with_both_pools() -> None:
    configs = load_pool_configs()
    assert {"rahman", "ilaiyaraaja"} <= set(configs)
    assert configs["rahman"].composer_names


def test_composer_matches_is_accent_and_case_insensitive() -> None:
    assert composer_matches("A.R. Rahman", CONFIG.composer_names)
    assert composer_matches("A. R. Rahmān", CONFIG.composer_names)
    assert not composer_matches("Ilaiyaraaja", CONFIG.composer_names)


def _song(
    catalog_id: str, composer: str | None = "A. R. Rahman", isrc: str | None = None
) -> dict[str, object]:
    attrs: dict[str, object] = {"name": f"song-{catalog_id}"}
    if composer is not None:
        attrs["composerName"] = composer
    if isrc is not None:
        attrs["isrc"] = isrc
    return {"id": catalog_id, "attributes": attrs}


def test_collector_filters_by_composer() -> None:
    c = _Collector(CONFIG)
    c.consider(_song("1", composer="A. R. Rahman"))
    c.consider(_song("2", composer="Some Other Composer"))
    assert [cid for cid, _ in c.ordered] == ["1"]


def test_collector_keeps_unknown_composer() -> None:
    # Composer absent -> can't disprove; keep it.
    c = _Collector(CONFIG)
    c.consider(_song("1", composer=None))
    assert [cid for cid, _ in c.ordered] == ["1"]


def test_collector_dedupes_by_isrc_and_id() -> None:
    c = _Collector(CONFIG)
    c.consider(_song("1", isrc="ISRC1"))
    c.consider(_song("2", isrc="ISRC1"))  # same recording, different catalog id
    c.consider(_song("1", isrc="ISRC1"))  # duplicate id
    assert [cid for cid, _ in c.ordered] == ["1"]


def test_collector_preserves_popularity_order() -> None:
    c = _Collector(CONFIG)
    for cid in ("a", "b", "c"):
        c.consider(_song(cid, isrc=cid))
    assert [cid for cid, _ in c.ordered] == ["a", "b", "c"]


def test_track_metadata_projection() -> None:
    meta = track_metadata(
        {
            "name": "Nenjame",
            "albumName": "May Maadham",
            "artistName": "S. P. Balasubrahmanyam",
            "composerName": "A. R. Rahman",
            "releaseDate": "1994-05-01",
            "durationInMillis": 312000,
        }
    )
    assert meta["title"] == "Nenjame"
    assert meta["year"] == 1994
    assert meta["duration_s"] == 312
