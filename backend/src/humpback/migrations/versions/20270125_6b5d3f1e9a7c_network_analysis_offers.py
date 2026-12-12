"""What servers of the open network gave as a track's sound analysis, until it's believed

Revision ID: 6b5d3f1e9a7c
Revises: 5a4c2e0d8f6b
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6b5d3f1e9a7c"
down_revision: str | None = "5a4c2e0d8f6b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "network_analysis_offers",
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rating_key", sa.BigInteger(), primary_key=True),
        sa.Column("key_id", sa.String(32), primary_key=True),
        sa.Column("audio_id", sa.Text(), nullable=False),
        sa.Column("measures", postgresql.JSONB(), nullable=False),
        sa.Column("styles", postgresql.JSONB(), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_network_analysis_offers_key_id", "network_analysis_offers", ["key_id"])


def downgrade() -> None:
    op.drop_table("network_analysis_offers")
