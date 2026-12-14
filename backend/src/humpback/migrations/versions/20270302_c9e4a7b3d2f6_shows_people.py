"""A paired server may be shown the names this server's people sign in with
(`peers.shows_people`, off until an admin turns it on).

Revision ID: c9e4a7b3d2f6
Revises: b8d3f6a2c9e5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c9e4a7b3d2f6"
down_revision = "b8d3f6a2c9e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "peers",
        sa.Column("shows_people", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("peers", "shows_people")
