"""share link stats

A link's numbers for its maker: opens, the last open, time listened, bytes sent; and who
opened it, as a keyed hash of their address (per link) with their country.

Revision ID: f2a7c1e9b305
Revises: c4f8a1d2e905
Create Date: 2026-12-04 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2a7c1e9b305"
down_revision: str | None = "c4f8a1d2e905"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "share_links", sa.Column("opens", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "share_links", sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "share_links", sa.Column("listened_s", sa.BigInteger(), server_default="0", nullable=False)
    )
    op.add_column(
        "share_links", sa.Column("bytes_sent", sa.BigInteger(), server_default="0", nullable=False)
    )
    op.create_table(
        "share_visitors",
        sa.Column("link_id", sa.Integer(), nullable=False),
        sa.Column("visitor", sa.String(32), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=True),
        sa.Column("first_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["link_id"], ["share_links.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("link_id", "visitor"),
    )


def downgrade() -> None:
    op.drop_table("share_visitors")
    for column in ("bytes_sent", "listened_s", "last_opened_at", "opens"):
        op.drop_column("share_links", column)
