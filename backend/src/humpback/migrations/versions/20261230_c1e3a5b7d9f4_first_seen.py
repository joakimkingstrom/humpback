"""first seen

When an artist or an album came into the library, kept from now on: what "new" is for the
actions on import in a library of Humpback's own (a file's date says nothing about when it
arrived). What's there already has none, so it's never new.

Revision ID: c1e3a5b7d9f4
Revises: b9d1f3a5c7e2
Create Date: 2026-12-30 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1e3a5b7d9f4"
down_revision: str | None = "b9d1f3a5c7e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("artists", "albums"):
        op.add_column(table, sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True))
        op.alter_column(table, "first_seen_at", server_default=sa.func.now())


def downgrade() -> None:
    for table in ("artists", "albums"):
        op.drop_column(table, "first_seen_at")
