"""`share_links.kind` takes "soniverse": a public link to a library's soniverse.

Revision ID: 6b1f4d8e2a95
Revises: 3c9e5a1d7f42
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "6b1f4d8e2a95"
down_revision = "3c9e5a1d7f42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "share_links", "kind", type_=sa.String(16), existing_type=sa.String(8), nullable=False
    )


def downgrade() -> None:
    op.execute("DELETE FROM share_links WHERE kind = 'soniverse'")
    op.alter_column(
        "share_links", "kind", type_=sa.String(8), existing_type=sa.String(16), nullable=False
    )
