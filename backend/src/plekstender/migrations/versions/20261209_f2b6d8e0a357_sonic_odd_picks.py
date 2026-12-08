"""sonic odd picks

A "which follows better?" round's picks can each be flagged as an odd one: counted for each
side, and kept to look into.

Revision ID: f2b6d8e0a357
Revises: e1a5c7d9f246
Create Date: 2026-12-09 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2b6d8e0a357"
down_revision: str | None = "e1a5c7d9f246"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name in ("plex_odd", "ours_odd"):
        op.add_column(
            "sonic_follow_rounds",
            sa.Column(name, sa.Boolean(), server_default=sa.text("false"), nullable=False),
        )


def downgrade() -> None:
    for name in ("ours_odd", "plex_odd"):
        op.drop_column("sonic_follow_rounds", name)
