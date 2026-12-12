"""How sources' listeners and reviewers rate albums

Revision ID: 7c6e4a2f0b8d
Revises: 6b5d3f1e9a7c
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c6e4a2f0b8d"
down_revision: str | None = "6b5d3f1e9a7c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "album_ratings",
        sa.Column("mbid", sa.String(36), primary_key=True),
        sa.Column("source", sa.String(24), primary_key=True),
        sa.Column("rating", sa.Float()),
        sa.Column("votes", sa.Integer()),
        sa.Column("url", sa.Text()),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("album_ratings")
