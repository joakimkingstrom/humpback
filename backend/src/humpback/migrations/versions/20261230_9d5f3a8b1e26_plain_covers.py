"""How much of an album's cover is one colour.

Revision ID: 9d5f3a8b1e26
Revises: 7b3e9a5c2d48
Create Date: 2026-12-30

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9d5f3a8b1e26"
down_revision: str | None = "7b3e9a5c2d48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("album_colours", sa.Column("plain", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("album_colours", "plain")
