"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-07-19

Hand-authored from music_agent_common.db.models (no live DB was available to
autogenerate against). Tables are created in FK-dependency order; constraint and
index names follow the metadata naming convention so future autogenerate runs
produce a clean diff.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("apple_storefront", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
    )

    op.create_table(
        "pools",
        sa.Column("pool_id", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("pool_id", name="pk_pools"),
    )

    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_sessions_user_id_users"),
        sa.PrimaryKeyConstraint("token_hash", name="pk_sessions"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])

    op.create_table(
        "music_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("encrypted_token", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_music_tokens_user_id_users"),
        sa.PrimaryKeyConstraint("user_id", name="pk_music_tokens"),
    )

    op.create_table(
        "events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("catalog_id", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("position_s", sa.Integer(), nullable=True),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_events_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_events"),
    )
    op.create_index(
        "ix_events_user_id_occurred_at",
        "events",
        ["user_id", sa.text("occurred_at DESC")],
    )

    op.create_table(
        "listen_sessions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("position_counter", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("recent_draws", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_listen_sessions_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_listen_sessions"),
    )
    op.create_index("ix_listen_sessions_user_id", "listen_sessions", ["user_id"])

    op.create_table(
        "rules",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("spec", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("priority", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("ttl_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_utterance", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_rules_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_rules"),
    )
    op.create_index("ix_rules_user_id", "rules", ["user_id"])

    op.create_table(
        "pool_tracks",
        sa.Column("pool_id", sa.String(length=64), nullable=False),
        sa.Column("catalog_id", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("global_rank", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["pool_id"], ["pools.pool_id"], name="fk_pool_tracks_pool_id_pools"),
        sa.PrimaryKeyConstraint("pool_id", "catalog_id", name="pk_pool_tracks"),
    )

    op.create_table(
        "user_track_stats",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("catalog_id", sa.Text(), nullable=False),
        sa.Column("plays", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("completes", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("skips", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("affinity", sa.Numeric(), nullable=True),
        sa.Column("last_played_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_user_track_stats_user_id_users"),
        sa.PrimaryKeyConstraint("user_id", "catalog_id", name="pk_user_track_stats"),
    )

    op.create_table(
        "queue_state",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("now_playing", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("upcoming", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_queue_state_user_id_users"),
        sa.PrimaryKeyConstraint("user_id", name="pk_queue_state"),
    )

    op.create_table(
        "queue_writes",
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_queue_writes_user_id_users"),
        sa.PrimaryKeyConstraint("request_id", name="pk_queue_writes"),
    )
    op.create_index("ix_queue_writes_user_id", "queue_writes", ["user_id"])

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("tool_calls", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("cost_estimate", sa.Numeric(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_agent_runs_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_agent_runs"),
    )
    op.create_index("ix_agent_runs_user_id", "agent_runs", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_runs_user_id", table_name="agent_runs")
    op.drop_table("agent_runs")
    op.drop_index("ix_queue_writes_user_id", table_name="queue_writes")
    op.drop_table("queue_writes")
    op.drop_table("queue_state")
    op.drop_table("user_track_stats")
    op.drop_table("pool_tracks")
    op.drop_index("ix_rules_user_id", table_name="rules")
    op.drop_table("rules")
    op.drop_index("ix_listen_sessions_user_id", table_name="listen_sessions")
    op.drop_table("listen_sessions")
    op.drop_index("ix_events_user_id_occurred_at", table_name="events")
    op.drop_table("events")
    op.drop_table("music_tokens")
    op.drop_index("ix_sessions_user_id", table_name="sessions")
    op.drop_table("sessions")
    op.drop_table("pools")
    op.drop_table("users")
