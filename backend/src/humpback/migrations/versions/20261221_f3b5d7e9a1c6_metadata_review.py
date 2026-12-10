"""metadata review

What the source said when a paired server's claim didn't match it, and when an admin
decided that what a stopped server gave is to stay.

Revision ID: f3b5d7e9a1c6
Revises: e1a3c5d7f9b4
Create Date: 2026-12-21 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f3b5d7e9a1c6"
down_revision: str | None = "e1a3c5d7f9b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("claims", sa.Column("found", postgresql.JSONB(), nullable=True))
    op.add_column("peer_metadata", sa.Column("kept_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("peer_metadata", "kept_at")
    op.drop_column("claims", "found")
