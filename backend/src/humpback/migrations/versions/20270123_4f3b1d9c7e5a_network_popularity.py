"""How popular servers of the open network say recordings are

Revision ID: 4f3b1d9c7e5a
Revises: 3e2a0c8b6d4f
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4f3b1d9c7e5a"
down_revision: str | None = "3e2a0c8b6d4f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "network_popularity",
        sa.Column("mbid", sa.String(36), primary_key=True),
        sa.Column(
            "server",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_network_popularity_server", "network_popularity", ["server"])


def downgrade() -> None:
    op.drop_table("network_popularity")
