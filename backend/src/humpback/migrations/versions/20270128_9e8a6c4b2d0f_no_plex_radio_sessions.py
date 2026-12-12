"""Saved sessions of Plex's radios and mixes carry on as their tracks

Revision ID: 9e8a6c4b2d0f
Revises: 8d7f5b3a1c9e
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "9e8a6c4b2d0f"
down_revision: str | None = "8d7f5b3a1c9e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Plex's own radios and mixes can't be started any more: what a session of one saved
    # (its tracks, and where it was) still plays.
    op.execute(
        "UPDATE saved_sessions SET source = NULL WHERE source->>'kind' IN ('station', 'mix')"
    )


def downgrade() -> None:
    pass
