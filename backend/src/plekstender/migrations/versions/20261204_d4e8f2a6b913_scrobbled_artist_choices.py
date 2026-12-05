"""scrobbled artist choices

Artists in someone's history the library doesn't have: hidden from "Scrobbled, not in your
library", or linked to one of the library's artists (their listens then count as theirs).

Revision ID: d4e8f2a6b913
Revises: c3d9e5f1a274
Create Date: 2026-12-04 23:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e8f2a6b913"
down_revision: str | None = "c3d9e5f1a274"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scrobbled_artist_choices",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("artist_key", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("server_id", sa.Integer(), nullable=True),
        sa.Column("rating_key", sa.BigInteger(), nullable=True),
        sa.Column("to_key", sa.Text(), nullable=True),
        sa.Column("chosen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "artist_key"),
    )


def downgrade() -> None:
    op.drop_table("scrobbled_artist_choices")
