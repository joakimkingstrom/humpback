"""Answers that were slightly off (a spelling, an accent): counted apart from mismatches

Revision ID: d4f6a8c0e2b5
Revises: c2e4a6b8d0f3
Create Date: 2027-01-11 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4f6a8c0e2b5"
down_revision: str | None = "c2e4a6b8d0f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "open_servers", sa.Column("near", sa.Integer(), nullable=False, server_default="0")
    )


def downgrade() -> None:
    op.drop_column("open_servers", "near")
