"""Taking turns in the games: the players' names and how many questions or rounds each.

Revision ID: 3e7b5c9a1f24
Revises: 5d8a3f1c7e92
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "3e7b5c9a1f24"
down_revision = "5d8a3f1c7e92"
branch_labels = None
depends_on = None

TABLES = ("quiz_games", "six_degrees_games")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table, sa.Column("players", postgresql.JSONB(none_as_null=True), nullable=True)
        )
        op.add_column(table, sa.Column("each", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "each")
        op.drop_column(table, "players")
