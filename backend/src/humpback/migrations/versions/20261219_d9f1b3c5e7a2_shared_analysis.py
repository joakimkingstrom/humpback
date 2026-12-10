"""shared analysis

How many of a shared library's tracks have their sound analysis here too, and why none do.

Revision ID: d9f1b3c5e7a2
Revises: c7e9a1b3d5f8
Create Date: 2026-12-19 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9f1b3c5e7a2"
down_revision: str | None = "c7e9a1b3d5f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "peer_libraries", sa.Column("analysed", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("peer_libraries", sa.Column("analysis_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("peer_libraries", "analysis_note")
    op.drop_column("peer_libraries", "analysed")
