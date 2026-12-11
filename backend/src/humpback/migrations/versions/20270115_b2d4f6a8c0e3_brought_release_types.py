"""Release types brought over from Plex, kept by the album's key

Revision ID: b2d4f6a8c0e3
Revises: a0c2e4b6d8f1
Create Date: 2027-01-15 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2d4f6a8c0e3"
down_revision: str | None = "a0c2e4b6d8f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "brought_release_types",
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rating_key", sa.BigInteger(), primary_key=True),
        sa.Column("release_type", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("brought_release_types")
