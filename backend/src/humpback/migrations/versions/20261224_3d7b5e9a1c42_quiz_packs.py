"""Offline quiz packs: a game made for the iPhone app to play offline is kept, unplayed, until
`quiz_games.kept_until`.

Revision ID: 3d7b5e9a1c42
Revises: 6f1c8a3e5b27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "3d7b5e9a1c42"
down_revision = "6f1c8a3e5b27"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("quiz_games", sa.Column("kept_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("quiz_games", "kept_until")
