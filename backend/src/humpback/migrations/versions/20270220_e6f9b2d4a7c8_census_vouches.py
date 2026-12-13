"""Census records of servers never met (`census_heard`), and which servers with standing
vouch for each record (`census_vouches`).

Revision ID: e6f9b2d4a7c8
Revises: d5e8a1c3f6b7
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e6f9b2d4a7c8"
down_revision = "d5e8a1c3f6b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "census_heard",
        sa.Column("key_id", sa.String(32), primary_key=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "census_vouches",
        sa.Column("key_id", sa.String(32), nullable=False),
        sa.Column(
            "by",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("key_id", "by"),
    )
    op.create_index("ix_census_vouches_by", "census_vouches", ["by"])


def downgrade() -> None:
    op.drop_index("ix_census_vouches_by", "census_vouches")
    op.drop_table("census_vouches")
    op.drop_table("census_heard")
