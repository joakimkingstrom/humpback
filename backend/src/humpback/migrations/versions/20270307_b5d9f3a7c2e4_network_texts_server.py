"""`network_texts.server` the length of the key it points to (`open_servers.key_id`, 32):
every value is one of those keys.

Revision ID: b5d9f3a7c2e4
Revises: a4c8e2f6b1d3
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b5d9f3a7c2e4"
down_revision = "a4c8e2f6b1d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "network_texts",
        "server",
        type_=sa.String(length=32),
        existing_type=sa.String(length=64),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "network_texts",
        "server",
        type_=sa.String(length=64),
        existing_type=sa.String(length=32),
        existing_nullable=False,
    )
