"""Dial teaching over the open network: the direction servers with standing say their
listeners taught a dial, in a model's numbers (`network_dials`).

Revision ID: f1a8c4b2d0e7
Revises: e0f7b3a1c9d6
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "f1a8c4b2d0e7"
down_revision = "e0f7b3a1c9d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "network_dials",
        sa.Column("dial", sa.String(16), primary_key=True),
        sa.Column("model", sa.String(200), primary_key=True),
        sa.Column(
            "server",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("answers", sa.Integer(), nullable=False),
        sa.Column("agreement", sa.Float(), nullable=False),
        sa.Column("direction", JSONB(), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_network_dials_server", "network_dials", ["server"])


def downgrade() -> None:
    op.drop_table("network_dials")
