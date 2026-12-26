"""Six degrees' levels: easy, medium, or hard (games before them were medium).

Revision ID: 7a2d9e4b6c18
Revises: 3e7b5c9a1f24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "7a2d9e4b6c18"
down_revision = "3e7b5c9a1f24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "six_degrees_games",
        sa.Column("level", sa.String(8), nullable=False, server_default="medium"),
    )


def downgrade() -> None:
    op.drop_column("six_degrees_games", "level")
