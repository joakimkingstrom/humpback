"""own library

A library of Plekstender's own beside Plex's: what kind a server row is, and the keys its
items are given (by what they are, not where their files are).

Revision ID: a1c4e7f9b2d3
Revises: e7a1c3d5f802
Create Date: 2026-12-11 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c4e7f9b2d3"
down_revision: str | None = "e7a1c3d5f802"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "plex_servers",
        sa.Column("kind", sa.String(length=8), server_default="plex", nullable=False),
    )
    op.create_table(
        "own_items",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("identity", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("server_id", "kind", "identity"),
    )


def downgrade() -> None:
    op.drop_table("own_items")
    op.drop_column("plex_servers", "kind")
