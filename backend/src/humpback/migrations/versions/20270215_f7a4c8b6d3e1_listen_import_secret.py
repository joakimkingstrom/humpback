"""A key an import needs for the whole of its run, encrypted (`listen_imports.secret_enc`,
purpose "listen_import.secret"): a Maloja server's API key, kept for resuming.

Revision ID: f7a4c8b6d3e1
Revises: e6f3b9a7c5d2
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f7a4c8b6d3e1"
down_revision = "e6f3b9a7c5d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("listen_imports", sa.Column("secret_enc", sa.Text()))


def downgrade() -> None:
    op.drop_column("listen_imports", "secret_enc")
