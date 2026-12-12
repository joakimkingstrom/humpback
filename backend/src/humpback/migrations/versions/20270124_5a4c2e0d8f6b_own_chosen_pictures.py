"""Pictures chosen for the artists and albums of a library of Humpback's own

Revision ID: 5a4c2e0d8f6b
Revises: 4f3b1d9c7e5a
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5a4c2e0d8f6b"
down_revision: str | None = "4f3b1d9c7e5a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "own_chosen_pictures",
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.String(8), primary_key=True),
        sa.Column("rating_key", sa.BigInteger(), primary_key=True),
        sa.Column("thumb", sa.Text(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("own_chosen_pictures")
