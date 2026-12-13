"""Every header picture and logo chosen for an artist, kept (`artist_picture_versions`):
nothing chosen is lost, and any can be used again.

Revision ID: a8b5d9c7e4f2
Revises: f7a4c8b6d3e1
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a8b5d9c7e4f2"
down_revision = "f7a4c8b6d3e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artist_picture_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mbid", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("ref", sa.Text()),
        sa.Column("sha256", sa.String(64)),
        sa.Column("view", postgresql.JSONB()),
        sa.Column("chosen_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_artist_picture_versions_mbid", "artist_picture_versions", ["mbid", "kind", "id"]
    )


def downgrade() -> None:
    op.drop_index("ix_artist_picture_versions_mbid", "artist_picture_versions")
    op.drop_table("artist_picture_versions")
