"""How many other servers chose each of fanart.tv's pictures for an artist
(`artist_picture_counts`): the popular ones, for the artists nobody here chose for.

Revision ID: b2c6e8f4a1d3
Revises: a8b5d9c7e4f2
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b2c6e8f4a1d3"
down_revision = "a8b5d9c7e4f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artist_picture_counts",
        sa.Column("mbid", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("picture_id", sa.String(12), nullable=False),
        sa.Column("servers", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("view", postgresql.JSONB()),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("mbid", "kind", "picture_id"),
    )


def downgrade() -> None:
    op.drop_table("artist_picture_counts")
