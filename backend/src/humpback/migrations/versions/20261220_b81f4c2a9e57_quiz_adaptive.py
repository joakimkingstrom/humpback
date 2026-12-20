"""The quiz's adaptive level: `quiz_games.bank` and `quiz_games.skill`.

Revision ID: b81f4c2a9e57
Revises: 7d4b2e9f1c36
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b81f4c2a9e57"
down_revision = "7d4b2e9f1c36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("quiz_games", sa.Column("bank", postgresql.JSONB(), nullable=True))
    op.add_column("quiz_games", sa.Column("skill", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("quiz_games", "skill")
    op.drop_column("quiz_games", "bank")
