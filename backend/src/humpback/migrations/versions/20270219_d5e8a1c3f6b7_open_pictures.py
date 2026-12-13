"""The header pictures and logos servers of the open network chose (`open_pictures`),
counted for what's popular.

Revision ID: d5e8a1c3f6b7
Revises: c4d7f9a2b5e6
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d5e8a1c3f6b7"
down_revision = "c4d7f9a2b5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "open_pictures",
        sa.Column("mbid", sa.String(36), nullable=False),
        sa.Column(
            "server",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("value", postgresql.JSONB()),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("mbid", "server"),
    )
    op.create_index("ix_open_pictures_server", "open_pictures", ["server"])


def downgrade() -> None:
    op.drop_index("ix_open_pictures_server", "open_pictures")
    op.drop_table("open_pictures")
