"""Album ratings over the open network: what servers with standing say a source rates an
album (`network_album_ratings`), and a rating here that came from their agreement
(`album_ratings.network`).

Revision ID: e0f7b3a1c9d6
Revises: d9e6a2f0b8c5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e0f7b3a1c9d6"
down_revision = "d9e6a2f0b8c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "network_album_ratings",
        sa.Column("mbid", sa.String(36), primary_key=True),
        sa.Column("source", sa.String(24), primary_key=True),
        sa.Column(
            "server",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rating", sa.Float(), nullable=False),
        sa.Column("votes", sa.Integer(), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_network_album_ratings_server", "network_album_ratings", ["server"])
    op.add_column(
        "album_ratings",
        sa.Column("network", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("album_ratings", "network")
    op.drop_table("network_album_ratings")
