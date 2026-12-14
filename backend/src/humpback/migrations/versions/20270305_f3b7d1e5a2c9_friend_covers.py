"""Album covers paired servers chose from sources (`friend_covers`,
humpback.federation.friends_artwork).

Revision ID: f3b7d1e5a2c9
Revises: e2a6c9d4f1b8
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f3b7d1e5a2c9"
down_revision = "e2a6c9d4f1b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "friend_covers",
        sa.Column(
            "peer_id",
            sa.Integer(),
            sa.ForeignKey("peers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("mbid", sa.String(length=36), primary_key=True),
        sa.Column("picture", sa.String(length=40), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_friend_covers_mbid", "friend_covers", ["mbid"])


def downgrade() -> None:
    op.drop_index("ix_friend_covers_mbid", table_name="friend_covers")
    op.drop_table("friend_covers")
