"""How many listen to artists' songs, as ListenBrainz counts them.

Revision ID: 6d3b9f2a8c51
Revises: 4f8a1c7e9b26
Create Date: 2026-12-27

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6d3b9f2a8c51"
down_revision: str | None = "4f8a1c7e9b26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "artist_counts",
        sa.Column("artist_mbid", sa.String(36), primary_key=True),
        sa.Column("source", sa.String(16), primary_key=True),
        sa.Column("titles", postgresql.JSONB(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    # (The numbers filled in from it go too: they'd be taken for the network's.)
    op.execute(
        """
        UPDATE tracks t SET popularity = NULL FROM network_filled f
        WHERE f.library_id = t.library_id AND f.item_key = t.item_key
          AND f.kind = 'popularity' AND f.given_by = 'listenbrainz'
        """
    )
    op.execute("DELETE FROM network_filled WHERE kind = 'popularity' AND given_by = 'listenbrainz'")
    op.drop_table("artist_counts")
