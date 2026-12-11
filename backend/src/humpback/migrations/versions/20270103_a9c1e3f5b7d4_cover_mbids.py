"""Covers by MusicBrainz ID: the recording a song was asked about, and the original artist's ID

Revision ID: a9c1e3f5b7d4
Revises: f7b9d1e3a5c2
Create Date: 2027-01-03 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9c1e3f5b7d4"
down_revision: str | None = "f7b9d1e3a5c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("song_covers", sa.Column("mbid", sa.String(36), nullable=True))
    op.add_column("song_covers", sa.Column("original_artist_mbid", sa.String(36), nullable=True))


def downgrade() -> None:
    op.drop_column("song_covers", "original_artist_mbid")
    op.drop_column("song_covers", "mbid")
