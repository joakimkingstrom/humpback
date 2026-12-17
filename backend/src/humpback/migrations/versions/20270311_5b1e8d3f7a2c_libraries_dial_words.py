"""`libraries.dial_words`: the words the owner gave a dial's two ends, by dial ("energy", or
one of the server's own by its slug); none at first, so every dial has its own words.

Revision ID: 5b1e8d3f7a2c
Revises: 7d2a4c9e1b6f
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5b1e8d3f7a2c"
down_revision = "7d2a4c9e1b6f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "libraries",
        sa.Column(
            "dial_words",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("libraries", "dial_words")
