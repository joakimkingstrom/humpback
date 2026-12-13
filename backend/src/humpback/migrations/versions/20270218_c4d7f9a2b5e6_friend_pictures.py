"""The header pictures and logos paired servers' people chose (`friend_pictures`), counted
for what's popular.

Revision ID: c4d7f9a2b5e6
Revises: b2c6e8f4a1d3
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c4d7f9a2b5e6"
down_revision = "b2c6e8f4a1d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "friend_pictures",
        sa.Column(
            "peer_id", sa.Integer(), sa.ForeignKey("peers.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("mbid", sa.String(36), nullable=False),
        sa.Column("value", postgresql.JSONB()),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("peer_id", "mbid"),
    )
    op.create_index("ix_friend_pictures_mbid", "friend_pictures", ["mbid"])


def downgrade() -> None:
    op.drop_index("ix_friend_pictures_mbid", "friend_pictures")
    op.drop_table("friend_pictures")
