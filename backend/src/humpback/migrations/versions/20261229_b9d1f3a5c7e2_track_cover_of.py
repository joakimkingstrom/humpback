"""track cover of

Whose song a cover is, on the track: what the file's "original artist" tag says
(`cover_of_tag`, read at the next scan) and what's shown (`cover_of`: the tag and the
cover lookups, by the Ingest rules). Until the rules are applied, what's shown is what the
lookups found, as before.

Revision ID: b9d1f3a5c7e2
Revises: a7c9e1b3d5f4
Create Date: 2026-12-29 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b9d1f3a5c7e2"
down_revision: str | None = "a7c9e1b3d5f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("cover_of_tag", sa.Text(), nullable=True))
    op.add_column("tracks", sa.Column("cover_of", sa.Text(), nullable=True))
    op.execute(
        """
        UPDATE tracks t SET cover_of = c.original_artist
        FROM song_covers c
        WHERE c.artist_key = t.artist_key AND c.title_norm = t.title_norm
          AND c.status = 'cover' AND c.original_artist IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_column("tracks", "cover_of")
    op.drop_column("tracks", "cover_of_tag")
