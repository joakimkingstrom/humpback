"""What a person's players are told to do by another of theirs (`player_commands`): pause, then
stop, when another carries on from it.

Revision ID: 9c4e2b7a1d35
Revises: 0ee6597a44de
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "9c4e2b7a1d35"
down_revision = "0ee6597a44de"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "player_commands",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("player", sa.String(80), nullable=False),
        sa.Column("command", sa.String(16), nullable=False),
        sa.Column("by_player", sa.String(80), nullable=True),
        sa.Column("by_client", sa.Text(), nullable=True),
        sa.Column("take_over", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "made_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("followed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_player_commands_player", "player_commands", ["user_id", "player"])
    op.create_index("ix_player_commands_by", "player_commands", ["user_id", "by_player"])


def downgrade() -> None:
    op.drop_table("player_commands")
