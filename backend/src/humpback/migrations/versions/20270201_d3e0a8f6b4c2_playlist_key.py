"""A built playlist's key in the library: plex_playlist_key -> playlist_key

Revision ID: d3e0a8f6b4c2
Revises: c2d9f7e5a3b1
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "d3e0a8f6b4c2"
down_revision: str | None = "c2d9f7e5a3b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("playlists", "plex_playlist_key", new_column_name="playlist_key")


def downgrade() -> None:
    op.alter_column("playlists", "playlist_key", new_column_name="plex_playlist_key")
