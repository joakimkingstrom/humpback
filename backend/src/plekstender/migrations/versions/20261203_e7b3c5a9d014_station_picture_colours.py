"""station picture colours

A station's picture can be in colours of its own (its look's three, changed); none: the look's.

Revision ID: e7b3c5a9d014
Revises: d4a8f2c6b913
Create Date: 2026-12-03 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e7b3c5a9d014"
down_revision: str | None = "d4a8f2c6b913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "radio_stations",
        sa.Column("picture_colours", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("radio_stations", "picture_colours")
