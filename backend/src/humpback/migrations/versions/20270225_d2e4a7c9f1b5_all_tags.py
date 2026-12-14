"""Every tag in a music file, for the tag editor (`media_files.all_tags`): kept when a file is
read, and read for a selection on asking.

Revision ID: d2e4a7c9f1b5
Revises: c1d3f6b8e2a4
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d2e4a7c9f1b5"
down_revision = "c1d3f6b8e2a4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("media_files", sa.Column("all_tags", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("media_files", "all_tags")
