"""Broadcasts: a public link to what someone's playing, and who's listening.

Revision ID: 5a1d8c3e7f26
Revises: c4a7e2b98d15
Create Date: 2026-12-27

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5a1d8c3e7f26"
down_revision: str | None = "c4a7e2b98d15"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIME = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "broadcasts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("token_enc", sa.Text(), nullable=False),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("library_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("player", sa.String(80), nullable=False),
        sa.Column("show_queue", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("most", sa.Integer(), server_default="20", nullable=False),
        sa.Column("started_at", TIME, nullable=False),
        sa.Column("expires_at", TIME, nullable=True),
        sa.Column("ended_at", TIME, nullable=True),
    )
    op.create_index(
        "uq_broadcasts_on_air",
        "broadcasts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "broadcast_listeners",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "broadcast_id",
            sa.Integer(),
            sa.ForeignKey("broadcasts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("since", TIME, nullable=False),
        sa.Column("seen_at", TIME, nullable=False),
        sa.Column("sent", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.create_index(
        "ix_broadcast_listeners_broadcast", "broadcast_listeners", ["broadcast_id", "seen_at"]
    )


def downgrade() -> None:
    op.drop_table("broadcast_listeners")
    op.drop_table("broadcasts")
