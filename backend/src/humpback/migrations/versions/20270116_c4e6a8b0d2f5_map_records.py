"""The network's map: the shape of each server's library, as it signed it

Revision ID: c4e6a8b0d2f5
Revises: b2d4f6a8c0e3
Create Date: 2027-01-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e6a8b0d2f5"
down_revision: str | None = "b2d4f6a8c0e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "map_records",
        sa.Column(
            "key_id",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_map_records_made_at", "map_records", ["made_at"])


def downgrade() -> None:
    op.drop_index("ix_map_records_made_at", table_name="map_records")
    op.drop_table("map_records")
