"""Where the words are on album covers, for the quiz to hide them.

Revision ID: c2a7e4d8f613
Revises: 9d5f3a8b1e26
Create Date: 2026-12-30

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c2a7e4d8f613"
down_revision: str | None = "9d5f3a8b1e26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cover_words",
        sa.Column("picture", sa.String(length=40), nullable=False),
        sa.Column("boxes", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("hidden", sa.Float(), nullable=False),
        sa.Column("plain", sa.Float(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("picture", name=op.f("pk_cover_words")),
    )


def downgrade() -> None:
    op.drop_table("cover_words")
