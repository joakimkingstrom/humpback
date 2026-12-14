"""How much this server asks of each outside service, day by day (humpback.service_use):
`service_use`, kept for 30 days.

Revision ID: b8d3f6a2c9e5
Revises: a7c2e5f9b1d4
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b8d3f6a2c9e5"
down_revision = "a7c2e5f9b1d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_use",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("service", sa.String(30), primary_key=True),
        sa.Column("requests", sa.BigInteger(), nullable=False),
        sa.Column("bytes", sa.BigInteger(), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("service_use")
