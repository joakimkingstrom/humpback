"""Offline Six degrees packs: a game made for the iPhone app to play offline is kept, unplayed,
until `six_degrees_games.kept_until`.

Revision ID: 9c4e2a7b5d13
Revises: 8b3f6d1a2e57
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "9c4e2a7b5d13"
down_revision = "8b3f6d1a2e57"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "six_degrees_games", sa.Column("kept_until", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("six_degrees_games", "kept_until")
