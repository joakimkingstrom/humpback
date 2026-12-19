"""`artist_years`: the years an artist has been active, by their MusicBrainz ID.

Revision ID: 9d2e7b4c1a63
Revises: 6b1f4d8e2a95
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "9d2e7b4c1a63"
down_revision = "6b1f4d8e2a95"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artist_years",
        sa.Column("mbid", sa.String(36), primary_key=True),
        sa.Column("periods", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(24)),
        sa.Column("url", sa.Text()),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("artist_years")
