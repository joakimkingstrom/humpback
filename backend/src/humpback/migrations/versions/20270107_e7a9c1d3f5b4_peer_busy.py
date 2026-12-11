"""A paired server that said it was busy: when it may be asked again

Revision ID: e7a9c1d3f5b4
Revises: d5f7b9c1e3a2
Create Date: 2027-01-07 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7a9c1d3f5b4"
down_revision: str | None = "d5f7b9c1e3a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("peers", sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("peers", "busy_until")
