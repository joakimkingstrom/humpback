"""`soniverse_points.genres`: each artist's genres, from their tags and what the analyser hears.
Those already placed have none: it's worked out again within the hour (sonic_artists.scan_due).

Revision ID: 4e8d2b6f1a93
Revises: 7f3a1c9e5b42
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "4e8d2b6f1a93"
down_revision = "7f3a1c9e5b42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("soniverse_points", sa.Column("genres", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("soniverse_points", "genres")
