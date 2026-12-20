"""The quiz: `quiz_games`.

Revision ID: 7d4b2e9f1c36
Revises: 3c7e9a1b5d42
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "7d4b2e9f1c36"
down_revision = "3c7e9a1b5d42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quiz_games",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("library_id", sa.Integer(), sa.ForeignKey("libraries.id", ondelete="SET NULL")),
        sa.Column("level", sa.String(8), nullable=False),
        sa.Column("questions", postgresql.JSONB(), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_quiz_games_user_time", "quiz_games", ["user_id", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_quiz_games_user_time", table_name="quiz_games")
    op.drop_table("quiz_games")
