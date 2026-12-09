"""saved sessions

Sessions saved for later in Play ("Save this session"): what was playing, kept a week
(plekstender.api.routes.saved_sessions).

Revision ID: c4a8e2f61d07
Revises: b7e3d1f8a254
Create Date: 2026-12-01 23:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4a8e2f61d07"
down_revision: str | None = "b7e3d1f8a254"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "saved_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "user_server_id",
            sa.Integer(),
            sa.ForeignKey("user_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=500), nullable=True),
        sa.Column("source", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("queue_id", sa.BigInteger(), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Float(), nullable=False),
        sa.Column("songs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_saved_sessions_user", "saved_sessions", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_saved_sessions_user", table_name="saved_sessions")
    op.drop_table("saved_sessions")
