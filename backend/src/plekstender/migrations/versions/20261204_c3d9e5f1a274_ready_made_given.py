"""ready made given

Which ready-made radio stations someone has been given, so one added later (Not heard in
10 years) is given out once too.

Revision ID: c3d9e5f1a274
Revises: a8d3f6b2c417
Create Date: 2026-12-04 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3d9e5f1a274"
down_revision: str | None = "a8d3f6b2c417"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_servers",
        sa.Column("ready_made_given", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_servers", "ready_made_given")
