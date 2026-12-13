"""How a server of the open network sees this one, as it last said (`sees_us`).

Revision ID: f7a0c3e5b8d9
Revises: e6f9b2d4a7c8
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f7a0c3e5b8d9"
down_revision = "e6f9b2d4a7c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("open_servers", sa.Column("sees_us", sa.String(20)))
    op.add_column("open_servers", sa.Column("sees_us_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("open_servers", "sees_us_at")
    op.drop_column("open_servers", "sees_us")
