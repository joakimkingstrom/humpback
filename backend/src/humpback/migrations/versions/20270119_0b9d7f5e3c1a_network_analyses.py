"""Tracks whose sound analysis a server of the open network gave

Revision ID: 0b9d7f5e3c1a
Revises: e7a9c1d3f5b8
Create Date: 2027-01-19 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0b9d7f5e3c1a"
down_revision: str | None = "e7a9c1d3f5b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "network_analyses",
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rating_key", sa.BigInteger(), primary_key=True),
        sa.Column("key_id", sa.String(32), nullable=False),
        sa.Column("audio_id", sa.Text(), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_network_analyses_key_id", "network_analyses", ["key_id"])


def downgrade() -> None:
    op.drop_table("network_analyses")
