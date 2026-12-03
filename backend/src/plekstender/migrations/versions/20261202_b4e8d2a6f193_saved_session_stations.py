"""saved session stations

A saved session keeps a station of Plekstender's that was playing, to carry it on.

Revision ID: b4e8d2a6f193
Revises: a7c3e91b4d58
Create Date: 2026-12-02 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b4e8d2a6f193"
down_revision: str | None = "a7c3e91b4d58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("saved_sessions", sa.Column("station", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("saved_sessions", "station")
