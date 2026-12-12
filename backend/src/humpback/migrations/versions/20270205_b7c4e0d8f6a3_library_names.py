"""Stored names that said Plex for the library's own things

Revision ID: b7c4e0d8f6a3
Revises: a6b3d9c7e5f2
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "b7c4e0d8f6a3"
down_revision: str | None = "a6b3d9c7e5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename(source: tuple[str, str], pin: tuple[str, str]) -> None:
    # A cover or a picture kept as the library had it.
    for table in ("album_covers", "artist_artwork"):
        op.execute(
            f"UPDATE {table} SET source = '{source[1]}' WHERE source = '{source[0]}'"  # noqa: S608
        )
    # Pinned and lately played playlists Humpback doesn't build, by their key.
    op.execute(
        f"""
        UPDATE users SET preferences = replace(
          preferences::text, '"key": "{pin[0]}:', '"key": "{pin[1]}:'
        )::jsonb
        WHERE preferences::text LIKE '%"key": "{pin[0]}:%'
        """  # noqa: S608
    )


def upgrade() -> None:
    _rename(("plex", "library"), ("plex", "other"))


def downgrade() -> None:
    _rename(("library", "plex"), ("other", "plex"))
