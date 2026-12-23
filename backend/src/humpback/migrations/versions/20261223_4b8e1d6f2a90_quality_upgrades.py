"""Quality upgrades: the better copies chosen for Lidarr to download, until they're in place.

Revision ID: 4b8e1d6f2a90
Revises: 7a2d9e4b6c18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "4b8e1d6f2a90"
down_revision = "7a2d9e4b6c18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quality_upgrades",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "library_id",
            sa.Integer(),
            sa.ForeignKey("libraries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("album_key", sa.BigInteger(), nullable=False),
        sa.Column("lidarr_album_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("quality", sa.String(40)),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_quality_upgrades_state", "quality_upgrades", ["state"])


def downgrade() -> None:
    op.drop_index("ix_quality_upgrades_state", table_name="quality_upgrades")
    op.drop_table("quality_upgrades")
