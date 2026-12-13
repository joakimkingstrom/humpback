"""The play queue an app saves over the Subsonic API (`app_play_queues`), and bookmarks
(`bookmarks`).

Revision ID: b9c2e5a7d1f3
Revises: a8b1d4f6c9e0
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b9c2e5a7d1f3"
down_revision = "a8b1d4f6c9e0"
branch_labels = None
depends_on = None


def _owners() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "library_id",
            sa.Integer(),
            sa.ForeignKey("libraries.id", ondelete="CASCADE"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "app_play_queues",
        *_owners(),
        sa.Column("item_keys", postgresql.JSONB(), nullable=False),
        sa.Column("current", sa.BigInteger()),
        sa.Column("position_ms", sa.BigInteger(), nullable=False),
        sa.Column("changed_by", sa.String(100)),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "library_id"),
    )
    op.create_table(
        "bookmarks",
        *_owners(),
        sa.Column("item_key", sa.BigInteger(), nullable=False),
        sa.Column("position_ms", sa.BigInteger(), nullable=False),
        sa.Column("comment", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "library_id", "item_key"),
    )


def downgrade() -> None:
    op.drop_table("bookmarks")
    op.drop_table("app_play_queues")
