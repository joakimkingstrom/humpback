"""station picture presets

A station's picture is drawn in one of the playlist image looks (a preset; none: the server's
default), with its seed.

Revision ID: c9f1b7e3a5d2
Revises: b4e8d2a6f193
Create Date: 2026-12-02 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9f1b7e3a5d2"
down_revision: str | None = "b4e8d2a6f193"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("radio_stations", sa.Column("picture_preset", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("radio_stations", "picture_preset")
