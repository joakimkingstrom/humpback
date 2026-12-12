"""What's written about an artist or album, by source.

Revision ID: 2d1f9b7a5c3e
Revises: 1c0e8a6f4b2d
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2d1f9b7a5c3e"
down_revision: str | None = "1c0e8a6f4b2d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "about_texts",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("source", sa.String(24), primary_key=True),
        sa.Column("text", sa.Text()),
        sa.Column("url", sa.Text()),
        sa.Column("revision", sa.String(40)),
        sa.Column("language", sa.String(12), nullable=False, server_default="en"),
        sa.Column("licence", sa.String(40)),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("about_texts")
