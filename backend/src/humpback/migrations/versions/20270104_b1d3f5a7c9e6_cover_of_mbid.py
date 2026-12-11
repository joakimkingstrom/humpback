"""Whose song a cover is, by MusicBrainz ID too: as the file's tag has it, and as it's shown

Revision ID: b1d3f5a7c9e6
Revises: a9c1e3f5b7d4
Create Date: 2027-01-04 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b1d3f5a7c9e6"
down_revision: str | None = "a9c1e3f5b7d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("cover_of_tag_mbid", sa.String(36), nullable=True))
    op.add_column("tracks", sa.Column("cover_of_mbid", sa.String(36), nullable=True))


def downgrade() -> None:
    op.drop_column("tracks", "cover_of_mbid")
    op.drop_column("tracks", "cover_of_tag_mbid")
