"""Gigs people add themselves, what each person shares, and what other servers shared

Revision ID: d6f8b0c2e4a7
Revises: c4e6a8b0d2f5
Create Date: 2027-01-17 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d6f8b0c2e4a7"
down_revision: str | None = "c4e6a8b0d2f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("live_shows", sa.Column("shared", sa.Boolean(), nullable=True))
    op.create_table(
        "live_sharing",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sources", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("from_network", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_table(
        "gig_records",
        sa.Column(
            "key_id",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("gig_records")
    op.drop_table("live_sharing")
    op.drop_column("live_shows", "shared")
