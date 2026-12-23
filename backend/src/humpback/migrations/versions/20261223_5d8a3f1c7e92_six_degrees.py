"""Six degrees, a game in Play → Games (`six_degrees_games`).

Revision ID: 5d8a3f1c7e92
Revises: 9c4e2b7a1d35
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5d8a3f1c7e92"
down_revision = "9c4e2b7a1d35"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "six_degrees_games",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "library_id",
            sa.Integer(),
            sa.ForeignKey("libraries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rounds", postgresql.JSONB(), nullable=False),
        sa.Column("current", sa.Integer(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("reached", sa.Integer(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_six_degrees_games_user_time", "six_degrees_games", ["user_id", "started_at"]
    )


def downgrade() -> None:
    op.drop_table("six_degrees_games")
