"""Remote control: what a command says beyond its kind (`player_commands.args`), and why it
wasn't done (`failed`); and on each player (`now_playing`) its volume, whether it can start
sound by itself, which queue version it holds, what kind of player it is, and when its line
was last seen open.

Revision ID: 6f1c8a3e5b27
Revises: 4b8e1d6f2a90
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "6f1c8a3e5b27"
down_revision = "4b8e1d6f2a90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "player_commands",
        sa.Column(
            "args", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )
    op.add_column("player_commands", sa.Column("failed", sa.String(40), nullable=True))
    op.add_column("now_playing", sa.Column("volume", sa.Float(), nullable=True))
    op.add_column("now_playing", sa.Column("muted", sa.Boolean(), nullable=True))
    op.add_column("now_playing", sa.Column("can_start", sa.Boolean(), nullable=True))
    op.add_column("now_playing", sa.Column("queue_version", sa.Integer(), nullable=True))
    op.add_column("now_playing", sa.Column("kind", sa.String(8), nullable=True))
    op.add_column(
        "now_playing", sa.Column("line_seen_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    for column in ("line_seen_at", "kind", "queue_version", "can_start", "muted", "volume"):
        op.drop_column("now_playing", column)
    op.drop_column("player_commands", "failed")
    op.drop_column("player_commands", "args")
