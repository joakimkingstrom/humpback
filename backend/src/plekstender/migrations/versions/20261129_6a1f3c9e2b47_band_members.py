"""band members

A band's members as MusicBrainz lists them, with a short Wikipedia summary and photo of each,
kept by the band's MusicBrainz ID for artist pages (plekstender.band_members).

Revision ID: 6a1f3c9e2b47
Revises: 4c8e1a7d3b52
Create Date: 2026-11-29 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6a1f3c9e2b47"
down_revision: str | None = "4c8e1a7d3b52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "band_members",
        sa.Column("mbid", sa.String(length=36), primary_key=True),
        sa.Column("is_group", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "members",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("band_members")
