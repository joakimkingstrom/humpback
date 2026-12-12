"""What Plex had for an item that the files don't say: date added, label, critic rating

Revision ID: e7a9c1d3f5b8
Revises: d6f8b0c2e4a7
Create Date: 2027-01-18 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7a9c1d3f5b8"
down_revision: str | None = "d6f8b0c2e4a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "brought_facts",
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rating_key", sa.BigInteger(), primary_key=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("critic_rating", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("brought_facts")
