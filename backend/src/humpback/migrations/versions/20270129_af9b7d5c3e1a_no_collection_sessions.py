"""Saved sessions of a Plex collection carry on as their tracks

Revision ID: af9b7d5c3e1a
Revises: 9e8a6c4b2d0f
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "af9b7d5c3e1a"
down_revision: str | None = "9e8a6c4b2d0f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plex's collections aren't shown or played any more: what a session of one saved
    # (its tracks, and where it was) still plays.
    op.execute("UPDATE saved_sessions SET source = NULL WHERE source->>'kind' = 'collection'")


def downgrade() -> None:
    pass
