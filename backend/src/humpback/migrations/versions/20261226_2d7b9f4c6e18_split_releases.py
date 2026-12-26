"""Split releases: an album's other artists, so it's listed under each of them.

Filled in by the next scan of the music folder.

Revision ID: 2d7b9f4c6e18
Revises: 9c4e2a7b5d13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "2d7b9f4c6e18"
down_revision = "9c4e2a7b5d13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "albums",
        sa.Column(
            "other_artist_keys",
            ARRAY(sa.BigInteger()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_albums_other_artists", "albums", ["other_artist_keys"], postgresql_using="gin"
    )


def downgrade() -> None:
    op.drop_index("ix_albums_other_artists", table_name="albums")
    op.drop_column("albums", "other_artist_keys")
