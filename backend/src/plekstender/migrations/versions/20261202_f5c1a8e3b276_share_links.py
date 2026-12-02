"""share links

Public links to an album or a song (plekstender.sharing).

Revision ID: f5c1a8e3b276
Revises: e2b7c94d1a38
Create Date: 2026-12-02 03:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f5c1a8e3b276"
down_revision: str | None = "e2b7c94d1a38"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "share_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "user_server_id",
            sa.Integer(),
            sa.ForeignKey("user_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("subtitle", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("plays", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_share_links_user", "share_links", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_share_links_user", table_name="share_links")
    op.drop_table("share_links")
