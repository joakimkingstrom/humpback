"""What a paired server has on offer for this one, kind by kind (`peers.offer`, asked every
hour, and `peers.offer_at`).

Revision ID: d1f5b8c4e3a7
Revises: c9e4a7b3d2f6
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d1f5b8c4e3a7"
down_revision = "c9e4a7b3d2f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("peers", sa.Column("offer", postgresql.JSONB()))
    op.add_column("peers", sa.Column("offer_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("peers", "offer_at")
    op.drop_column("peers", "offer")
