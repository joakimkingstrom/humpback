"""sonic curves

Each dial along a track, a digit for every ten seconds of it, for the player's progress bar.

Revision ID: b4d8f0a2c579
Revises: a3c7e9f1b468
Create Date: 2026-12-09 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b4d8f0a2c579"
down_revision: str | None = "a3c7e9f1b468"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "track_analyses",
        sa.Column("curves", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("track_analyses", "curves")
