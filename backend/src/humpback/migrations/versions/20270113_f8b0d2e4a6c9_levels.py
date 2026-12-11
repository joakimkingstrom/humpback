"""How sure an agreed answer is, and answers another server has cast doubt on

Revision ID: f8b0d2e4a6c9
Revises: e6a8c0d2f4b7
Create Date: 2027-01-13 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f8b0d2e4a6c9"
down_revision: str | None = "e6a8c0d2f4b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agreed_claims",
        sa.Column("level", sa.String(12), nullable=False, server_default="agreed"),
    )
    op.add_column("open_claims", sa.Column("doubted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("open_claims", "doubted_at")
    op.drop_column("agreed_claims", "level")
