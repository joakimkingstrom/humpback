"""moar added

The songs MOAR! has added for each person, left out of its picks for 30 days
(plekstender.player.moar).

Revision ID: d81f3a6c2e95
Revises: c4a8e2f61d07
Create Date: 2026-12-02 01:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d81f3a6c2e95"
down_revision: str | None = "c4a8e2f61d07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "moar_added",
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "server_id", "rating_key"),
    )


def downgrade() -> None:
    op.drop_table("moar_added")
