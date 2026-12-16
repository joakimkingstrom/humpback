"""`libraries.tuner_hidden`: the dials the owner left out of the DJ button's (a playing
station's dials), by name; none at first, so every dial shows as before.

Revision ID: 3c8e1f5a9d2b
Revises: 0880ed5aafb0
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "3c8e1f5a9d2b"
down_revision = "0880ed5aafb0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "libraries",
        sa.Column(
            "tuner_hidden",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("libraries", "tuner_hidden")
