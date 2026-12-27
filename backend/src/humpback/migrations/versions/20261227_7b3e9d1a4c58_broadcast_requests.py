"""Broadcasts: listeners ask for tracks and vote for them, and the quality they're sent.

Revision ID: 7b3e9d1a4c58
Revises: 5a1d8c3e7f26
Create Date: 2026-12-27

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b3e9d1a4c58"
down_revision: str | None = "5a1d8c3e7f26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "broadcasts", sa.Column("can", sa.String(8), server_default="listen", nullable=False)
    )
    op.add_column(
        "broadcasts",
        sa.Column("quality", sa.String(8), server_default="original", nullable=False),
    )
    op.add_column("broadcasts", sa.Column("from_playlist", sa.BigInteger(), nullable=True))
    op.add_column(
        "broadcasts", sa.Column("auto_add", sa.Boolean(), server_default="false", nullable=False)
    )
    op.add_column(
        "broadcasts",
        sa.Column("requests_open", sa.Boolean(), server_default="true", nullable=False),
    )
    op.add_column("broadcast_listeners", sa.Column("visitor", sa.String(64), nullable=True))
    op.create_table(
        "broadcast_requests",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "broadcast_id",
            sa.Integer(),
            sa.ForeignKey("broadcasts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_key", sa.BigInteger(), nullable=False),
        sa.Column("visitor", sa.String(64), nullable=False),
        sa.Column("name", sa.String(24), nullable=True),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("broadcast_id", "item_key", name="uq_broadcast_requests_track"),
    )
    op.create_table(
        "broadcast_votes",
        sa.Column(
            "request_id",
            sa.BigInteger(),
            sa.ForeignKey("broadcast_requests.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("visitor", sa.String(64), primary_key=True),
    )
    op.create_table(
        "broadcast_blocks",
        sa.Column(
            "broadcast_id",
            sa.Integer(),
            sa.ForeignKey("broadcasts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("visitor", sa.String(64), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("broadcast_blocks")
    op.drop_table("broadcast_votes")
    op.drop_table("broadcast_requests")
    op.drop_column("broadcast_listeners", "visitor")
    for column in ("requests_open", "auto_add", "from_playlist", "quality", "can"):
        op.drop_column("broadcasts", column)
