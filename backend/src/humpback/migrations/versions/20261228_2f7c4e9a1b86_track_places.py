"""Each track's place among its artist's, 0 to 100.

Revision ID: 2f7c4e9a1b86
Revises: 6d3b9f2a8c51
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "2f7c4e9a1b86"
down_revision: str | None = "6d3b9f2a8c51"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # (Worked out by the worker within ten minutes: humpback.sync.places.)
    op.add_column("tracks", sa.Column("place", sa.REAL(), nullable=True))
    op.add_column(
        "tracks",
        sa.Column("place_filled", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("tracks", "place_filled")
    op.drop_column("tracks", "place")
