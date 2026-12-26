"""`sonic_scans.tags`: a hash of the genre and style tags the soniverse was worked out from,
so it's worked out again when they change.

Revision ID: 9b5e1d7c3f08
Revises: 4e8d2b6f1a93
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "9b5e1d7c3f08"
down_revision = "4e8d2b6f1a93"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sonic_scans", sa.Column("tags", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("sonic_scans", "tags")
