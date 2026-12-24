"""Covers from picture plugins: room in `album_covers.source` for a plugin's name
("plugin:<id>").

Revision ID: 8b3f6d1a2e57
Revises: 5e2a7c9d4b16
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "8b3f6d1a2e57"
down_revision = "5e2a7c9d4b16"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("album_covers", "source", type_=sa.String(48), existing_nullable=True)


def downgrade() -> None:
    op.execute("UPDATE album_covers SET source = 'search' WHERE source LIKE 'plugin:%'")
    op.alter_column("album_covers", "source", type_=sa.String(32), existing_nullable=True)
