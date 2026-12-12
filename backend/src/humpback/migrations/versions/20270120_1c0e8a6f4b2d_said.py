"""What servers of the open network say that no source can be asked about

Revision ID: 1c0e8a6f4b2d
Revises: 0b9d7f5e3c1a
Create Date: 2027-01-20 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "1c0e8a6f4b2d"
down_revision: str | None = "0b9d7f5e3c1a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "said",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column(
            "server",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_said_server", "said", ["server"])
    op.create_table(
        "network_filled",
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rating_key", sa.BigInteger(), primary_key=True),
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column(
            "filled_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("network_filled")
    op.drop_table("said")
