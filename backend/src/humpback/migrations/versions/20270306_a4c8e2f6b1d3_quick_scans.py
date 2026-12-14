"""Quick scans on their own switch per music folder (`music_folders.quick_auto`):
`scan_auto` is now only the scheduled re-scan. Each folder keeps what it had.

Revision ID: a4c8e2f6b1d3
Revises: f3b7d1e5a2c9
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a4c8e2f6b1d3"
down_revision = "f3b7d1e5a2c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "music_folders",
        sa.Column("quick_auto", sa.Boolean(), server_default="false", nullable=False),
    )
    op.execute("UPDATE music_folders SET quick_auto = scan_auto")


def downgrade() -> None:
    op.execute("UPDATE music_folders SET scan_auto = scan_auto OR quick_auto")
    op.drop_column("music_folders", "quick_auto")
