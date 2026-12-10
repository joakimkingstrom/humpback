"""sonic revision

Which revision of humpback-sonic's results file was last copied: the analyser puts results
right where they stand (a style's name, a measure dropped) and raises it, and every track's
numbers are then read again.

Revision ID: b7d9f1a3c5e2
Revises: a5c7e9b1d3f8
Create Date: 2026-12-23 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d9f1a3c5e2"
down_revision: str | None = "a5c7e9b1d3f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sonic_imports", sa.Column("revision", sa.Integer(), server_default="0", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("sonic_imports", "revision")
