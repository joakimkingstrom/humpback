"""The lyrics files beside a track as they were when last read, so only changed ones are read

Revision ID: c3e5a7b9d1f8
Revises: b1d3f5a7c9e6
Create Date: 2027-01-05 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3e5a7b9d1f8"
down_revision: str | None = "b1d3f5a7c9e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("media_files", sa.Column("lyrics_seen", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("media_files", "lyrics_seen")
