"""sonic neighbours

The artists Plex's sonic analysis says sound like each other, per server (scanned weekly),
and when each server was last scanned.

Revision ID: e5f9a3b7c124
Revises: d4e8f2a6b913
Create Date: 2026-12-05 00:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f9a3b7c124"
down_revision: str | None = "d4e8f2a6b913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sonic_neighbours",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("artist_rating_key", sa.BigInteger(), nullable=False),
        sa.Column("neighbour_rating_key", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("server_id", "artist_rating_key", "neighbour_rating_key"),
    )
    op.create_table(
        "sonic_scans",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("artists", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("links", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("server_id"),
    )


def downgrade() -> None:
    op.drop_table("sonic_scans")
    op.drop_table("sonic_neighbours")
