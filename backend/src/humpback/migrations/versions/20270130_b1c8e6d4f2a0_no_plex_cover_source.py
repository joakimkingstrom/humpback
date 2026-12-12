"""Plex's posters aren't a source of album covers: out of people's preferences

Revision ID: b1c8e6d4f2a0
Revises: af9b7d5c3e1a
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "b1c8e6d4f2a0"
down_revision: str | None = "af9b7d5c3e1a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The source an album opens on: back to the default.
    op.execute(
        "UPDATE users SET preferences = preferences - 'cover_source'"
        " WHERE preferences->>'cover_source' = 'plex'"
    )
    # The order of the sources' tabs: without it.
    op.execute(
        "UPDATE users SET preferences = jsonb_set(preferences, '{cover_tabs}',"
        " (preferences->'cover_tabs') - 'plex')"
        " WHERE jsonb_typeof(preferences->'cover_tabs') = 'array'"
        " AND preferences->'cover_tabs' @> '[\"plex\"]'"
    )


def downgrade() -> None:
    pass
