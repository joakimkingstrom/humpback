"""What a notification tells of, so several about new music are told as one total.

Revision ID: c4a7e2b98d15
Revises: 9b5e1d7c3f08
Create Date: 2026-12-26

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4a7e2b98d15"
down_revision: str | None = "9b5e1d7c3f08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "notifications",
        sa.Column("about", postgresql.JSONB(none_as_null=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("notifications", "about")
