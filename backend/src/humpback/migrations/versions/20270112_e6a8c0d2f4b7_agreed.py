"""What servers of the open network with standing agree on

Revision ID: e6a8c0d2f4b7
Revises: d4f6a8c0e2b5
Create Date: 2027-01-12 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e6a8c0d2f4b7"
down_revision: str | None = "d4f6a8c0e2b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agreed_claims",
        sa.Column("key", sa.String(60), primary_key=True),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "agreed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("servers", postgresql.JSONB(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "metadata_suggestions",
        sa.Column("network", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("metadata_suggestions", "network")
    op.drop_table("agreed_claims")
