"""Schema smoke tests — pure metadata introspection, no database required.

Guards the invariants from spec §5 that are easy to break silently: the full
table set, composite primary keys, the events read index, and the shared-vs-
per-user split.
"""

from __future__ import annotations

# Importing the models module registers every table on Base.metadata.
import music_agent_common.db.models  # noqa: F401
from music_agent_common.db.base import Base

EXPECTED_TABLES = {
    "users",
    "sessions",
    "music_tokens",
    "events",
    "listen_sessions",
    "rules",
    "pools",
    "pool_tracks",
    "user_track_stats",
    "queue_state",
    "queue_writes",
    "agent_runs",
}


def test_all_tables_present() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_composite_primary_keys() -> None:
    pool_tracks = Base.metadata.tables["pool_tracks"]
    assert [c.name for c in pool_tracks.primary_key.columns] == ["pool_id", "catalog_id"]

    user_track_stats = Base.metadata.tables["user_track_stats"]
    assert [c.name for c in user_track_stats.primary_key.columns] == [
        "user_id",
        "catalog_id",
    ]


def test_events_has_user_occurred_index() -> None:
    events = Base.metadata.tables["events"]
    index_names = {ix.name for ix in events.indexes}
    assert "ix_events_user_id_occurred_at" in index_names


def test_shared_tables_have_no_user_id() -> None:
    # pools and pool_tracks are global/shared: they must never carry user_id.
    for table_name in ("pools", "pool_tracks"):
        columns = set(Base.metadata.tables[table_name].columns.keys())
        assert "user_id" not in columns, table_name


def test_per_user_tables_carry_user_id() -> None:
    # `users` is the identity anchor (its PK is `id`); `pools`/`pool_tracks` are
    # global. Every other table is per-user and references the user via a
    # `user_id` column (sometimes as its own PK, e.g. music_tokens/queue_state).
    per_user = EXPECTED_TABLES - {"pools", "pool_tracks", "users"}
    for table_name in per_user:
        columns = set(Base.metadata.tables[table_name].columns.keys())
        assert "user_id" in columns, table_name


def test_pool_tracks_metadata_column_named_metadata() -> None:
    # The ORM attribute is renamed to track_metadata, but the DB column stays
    # `metadata` (the attribute name must not leak into the schema).
    pool_tracks = Base.metadata.tables["pool_tracks"]
    assert "metadata" in pool_tracks.columns
    assert "track_metadata" not in pool_tracks.columns
