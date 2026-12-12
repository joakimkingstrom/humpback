"""Texts over the open network: what servers list, and which texts here came that way

Revision ID: 3e2a0c8b6d4f
Revises: 2d1f9b7a5c3e
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3e2a0c8b6d4f"
down_revision: str | None = "2d1f9b7a5c3e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "about_texts",
        sa.Column("network", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("about_texts", sa.Column("sha256", sa.String(64)))
    op.execute(
        "UPDATE about_texts SET sha256 = encode(sha256(convert_to("
        "coalesce(url, '') || E'\\n' || text, 'UTF8')), 'hex') WHERE text IS NOT NULL"
    )
    op.create_table(
        "network_texts",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("source", sa.String(24), primary_key=True),
        sa.Column(
            "server",
            sa.String(64),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("language", sa.String(12), nullable=False),
        sa.Column("revision", sa.String(40), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("length", sa.Integer(), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_network_texts_server", "network_texts", ["server"])


def downgrade() -> None:
    op.drop_table("network_texts")
    op.drop_column("about_texts", "sha256")
    op.drop_column("about_texts", "network")
