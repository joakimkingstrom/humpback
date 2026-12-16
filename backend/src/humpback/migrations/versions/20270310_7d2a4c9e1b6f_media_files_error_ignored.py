"""`media_files.error_ignored`: a file that couldn't be scanned, looked at and ignored
(Folders), isn't counted until it changes and is read again.

Revision ID: 7d2a4c9e1b6f
Revises: 3c8e1f5a9d2b
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "7d2a4c9e1b6f"
down_revision = "3c8e1f5a9d2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "media_files",
        sa.Column("error_ignored", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("media_files", "error_ignored")
