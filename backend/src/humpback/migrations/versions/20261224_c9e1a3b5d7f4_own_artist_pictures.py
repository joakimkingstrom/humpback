"""own artist pictures

Artists' pictures brought over from Plex to the library of Humpback's own: which artist has
which, kept apart from the library's rows (those are made again from the files).

Revision ID: c9e1a3b5d7f4
Revises: b7d9f1a3c5e2
Create Date: 2026-12-24 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9e1a3b5d7f4"
down_revision: str | None = "b7d9f1a3c5e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "own_artist_pictures",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("thumb", sa.Text(), nullable=True),
        sa.Column("art", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["server_id"],
            ["plex_servers.id"],
            name=op.f("fk_own_artist_pictures_server_id_plex_servers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("server_id", "rating_key", name=op.f("pk_own_artist_pictures")),
    )


def downgrade() -> None:
    op.drop_table("own_artist_pictures")
