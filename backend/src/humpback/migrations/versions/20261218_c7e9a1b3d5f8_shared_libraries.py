"""shared libraries

A paired server's library, shared with people here: what each has been offered and has
accepted, the copy of the other server's catalogue, and which of our items it has. And what
a person there has been sent from here, for their day's allowance.

Revision ID: c7e9a1b3d5f8
Revises: b5d7f9a1c3e6
Create Date: 2026-12-18 10:00:00.000000
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "c7e9a1b3d5f8"
down_revision: str | None = "b5d7f9a1c3e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _when(name: str, nullable: bool = True) -> sa.Column[Any]:
    if nullable:
        return sa.Column(name, sa.DateTime(timezone=True), nullable=True)
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _count(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.Integer(), server_default="0", nullable=False)


def upgrade() -> None:
    op.add_column(
        "peers",
        sa.Column("stream_mb_per_day", sa.Integer(), server_default="2000", nullable=False),
    )
    op.add_column(
        "peer_grants", sa.Column("bytes_sent", sa.BigInteger(), server_default="0", nullable=False)
    )
    op.add_column("peer_grants", sa.Column("bytes_day", sa.Date(), nullable=True))
    op.add_column(
        "peer_grants", sa.Column("bytes_today", sa.BigInteger(), server_default="0", nullable=False)
    )
    op.add_column("peer_grants", _count("tracks_sent"))
    op.add_column("peer_grants", _when("last_used_at"))
    op.create_table(
        "peer_libraries",
        sa.Column("peer_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=True),
        sa.Column("synced_version", sa.String(length=64), nullable=True),
        _when("synced_at"),
        _when("checked_at"),
        _count("artists"),
        _count("albums"),
        _count("tracks"),
        _count("doubles"),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["peer_id"], ["peers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("peer_id"),
    )
    op.create_table(
        "peer_shares",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("peer_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        _when("offered_at", nullable=False),
        _when("accepted_at"),
        sa.ForeignKeyConstraint(["peer_id"], ["peers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("peer_id", "user_id"),
    )
    op.create_index("ix_peer_shares_peer_id", "peer_shares", ["peer_id"])
    op.create_index("ix_peer_shares_user_id", "peer_shares", ["user_id"])
    op.create_table(
        "shared_items",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("peer_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("remote_key", sa.BigInteger(), nullable=False),
        sa.Column("suffix", sa.String(length=8), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["peer_id"], ["peers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("server_id", "rating_key", "peer_id"),
    )
    op.create_index("ix_shared_items_peer", "shared_items", ["peer_id", "kind"])


def downgrade() -> None:
    op.drop_table("shared_items")
    op.drop_table("peer_shares")
    op.drop_table("peer_libraries")
    for column in ("last_used_at", "tracks_sent", "bytes_today", "bytes_day", "bytes_sent"):
        op.drop_column("peer_grants", column)
    op.drop_column("peers", "stream_mb_per_day")
