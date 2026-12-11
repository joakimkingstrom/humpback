"""neighbour rank

How near a sonic neighbour is among an artist's (0: the nearest), for the neighbours worked
out from our own analysis: the artist page lists them the closest first. Plex's, already
kept, have none.

Revision ID: d3f5b7c9e1a6
Revises: c1e3a5b7d9f4
Create Date: 2026-12-31 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d3f5b7c9e1a6"
down_revision: str | None = "c1e3a5b7d9f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sonic_neighbours", sa.Column("rank", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("sonic_neighbours", "rank")
