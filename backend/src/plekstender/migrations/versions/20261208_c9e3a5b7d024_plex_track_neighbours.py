"""plex track neighbours

The tracks Plex's sonic analysis says sound like a sample of each artist's tracks, kept by
what the tracks are (file, MusicBrainz ID, names) rather than only by Plex's keys, and which
artists have been asked about.

Revision ID: c9e3a5b7d024
Revises: b8d2f4a6c913
Create Date: 2026-12-08 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e3a5b7d024"
down_revision: str | None = "b8d2f4a6c913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "plex_sonic_tracks",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("mbid", sa.String(length=64), nullable=True),
        sa.Column("file_path", sa.Text(), nullable=True),
        sa.Column("artist", sa.Text(), nullable=True),
        sa.Column("album", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("server_id", "rating_key"),
    )
    op.create_table(
        "plex_track_neighbours",
        sa.Column("track_id", sa.BigInteger(), nullable=False),
        sa.Column("neighbour_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("distance", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["track_id"], ["plex_sonic_tracks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["neighbour_id"], ["plex_sonic_tracks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("track_id", "neighbour_id"),
    )
    op.create_index(
        "ix_plex_track_neighbours_neighbour_id", "plex_track_neighbours", ["neighbour_id"]
    )
    op.create_table(
        "plex_track_harvests",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("artist_rating_key", sa.BigInteger(), nullable=False),
        sa.Column("tracks", sa.Integer(), nullable=False),
        sa.Column("asked", sa.Integer(), nullable=False),
        sa.Column("neighbours", sa.Integer(), nullable=False),
        sa.Column("harvested_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("server_id", "artist_rating_key"),
    )


def downgrade() -> None:
    op.drop_table("plex_track_harvests")
    op.drop_table("plex_track_neighbours")
    op.drop_table("plex_sonic_tracks")
