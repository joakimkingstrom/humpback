"""What a player says of its fades, for a broadcast's listeners.

Revision ID: 9e2c6f4b1d73
Revises: 7b3e9d1a4c58
Create Date: 2026-12-27

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "9e2c6f4b1d73"
down_revision: str | None = "7b3e9d1a4c58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("now_playing", sa.Column("fades", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("now_playing", "fades")
