"""own library playing

Playing a library of Plekstender's own: how each file's sound is stored (what the player goes
by for its quality), and the play queues Plex would otherwise keep.

Revision ID: b3d5f7a9c1e4
Revises: a1c4e7f9b2d3
Create Date: 2026-12-12 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b3d5f7a9c1e4"
down_revision: str | None = "a1c4e7f9b2d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("media_files", sa.Column("audio", postgresql.JSONB(), nullable=True))
    op.create_table(
        "own_queues",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("selected_item_id", sa.BigInteger(), nullable=True),
        sa.Column("shuffled", sa.Boolean(), nullable=False),
        sa.Column("next_item_id", sa.BigInteger(), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("unshuffled", postgresql.JSONB(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_own_queues_user", "own_queues", ["user_id", "used_at"])


def downgrade() -> None:
    op.drop_index("ix_own_queues_user", table_name="own_queues")
    op.drop_table("own_queues")
    op.drop_column("media_files", "audio")
