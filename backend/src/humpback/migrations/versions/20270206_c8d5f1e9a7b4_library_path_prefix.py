"""The path a library's own tracks start with: `plex_path_prefix` is `library_path_prefix`.

For a library of Humpback's own it's the music folder; for a Plex server that's being
brought over, the folder as Plex names it. Either way it's the library's, not Plex's.

Revision ID: c8d5f1e9a7b4
Revises: b7c4e0d8f6a3
"""

from __future__ import annotations

from alembic import op

revision = "c8d5f1e9a7b4"
down_revision = "b7c4e0d8f6a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("libraries", "plex_path_prefix", new_column_name="library_path_prefix")


def downgrade() -> None:
    op.alter_column("libraries", "library_path_prefix", new_column_name="plex_path_prefix")
