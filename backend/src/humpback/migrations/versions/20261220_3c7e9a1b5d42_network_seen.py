"""Open network: `network_seen`, so a signed request isn't answered twice.

Revision ID: 3c7e9a1b5d42
Revises: 5a8c3e1f7b24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "3c7e9a1b5d42"
down_revision = "5a8c3e1f7b24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "network_seen",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column(
            "seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_network_seen_at", "network_seen", ["seen_at"])


def downgrade() -> None:
    op.drop_index("ix_network_seen_at", table_name="network_seen")
    op.drop_table("network_seen")
