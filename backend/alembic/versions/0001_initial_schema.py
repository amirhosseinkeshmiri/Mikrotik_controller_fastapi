"""Create the initial application schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scope", sa.String(length=255), nullable=False),
        sa.Column("identity", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_rate_limit_lookup",
        "rate_limit_events",
        ["scope", "identity", "created_at"],
    )

    op.create_table(
        "usage_collections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collection_key", sa.String(length=255), nullable=False, unique=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("lease_owner", sa.String(length=64), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("mikrotik_username", sa.String(length=255), nullable=False),
        sa.Column("traffic_limit_bytes", sa.BigInteger(), nullable=False),
        sa.Column("device_limit", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("sync_status", sa.String(length=32), nullable=False),
        sa.Column("sync_error", sa.String(length=1024), nullable=True),
        sa.Column("usage_offset_in", sa.BigInteger(), nullable=False),
        sa.Column("usage_offset_out", sa.BigInteger(), nullable=False),
        sa.Column("last_router_bytes_in", sa.BigInteger(), nullable=False),
        sa.Column("last_router_bytes_out", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_users_mikrotik_username",
        "users",
        ["mikrotik_username"],
        unique=True,
    )

    op.create_table(
        "daily_usage_baselines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("utc_day", sa.Date(), nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("user_id", "utc_day", name="uq_daily_usage_user_day"),
    )

    op.create_table(
        "usage_resets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False, unique=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("pre_reset_raw_in", sa.BigInteger(), nullable=False),
        sa.Column("pre_reset_raw_out", sa.BigInteger(), nullable=False),
        sa.Column("prior_offset_in", sa.BigInteger(), nullable=False),
        sa.Column("prior_offset_out", sa.BigInteger(), nullable=False),
        sa.Column("post_reset_raw_in", sa.BigInteger(), nullable=True),
        sa.Column("post_reset_raw_out", sa.BigInteger(), nullable=True),
        sa.Column("error", sa.String(length=1024), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reset_attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "usage_samples",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bytes_in", sa.BigInteger(), nullable=False),
        sa.Column("bytes_out", sa.BigInteger(), nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), nullable=False),
        sa.Column(
            "usage_reset_id",
            sa.Integer(),
            sa.ForeignKey("usage_resets.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        sa.Column(
            "collection_id",
            sa.Integer(),
            sa.ForeignKey("usage_collections.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("sampled_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id", "collection_id", name="uq_usage_sample_collection"
        ),
    )
    op.create_index(
        "ix_usage_samples_user_sampled",
        "usage_samples",
        ["user_id", "sampled_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_usage_samples_user_sampled", table_name="usage_samples")
    op.drop_table("usage_samples")
    op.drop_table("usage_resets")
    op.drop_table("daily_usage_baselines")
    op.drop_index("ix_users_mikrotik_username", table_name="users")
    op.drop_table("users")
    op.drop_table("usage_collections")
    op.drop_index("ix_rate_limit_lookup", table_name="rate_limit_events")
    op.drop_table("rate_limit_events")
