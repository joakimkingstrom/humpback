"""Which paired server gave a text or an album's rating (`about_texts.given_by`,
`album_ratings.given_by`): none for what the open network agreed on or this server asked
itself.

Revision ID: d5e2a8f6b4c1
Revises: c4d1f7e5a3b0
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d5e2a8f6b4c1"
down_revision = "c4d1f7e5a3b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("about_texts", sa.Column("given_by", sa.String(32)))
    op.create_index("ix_about_texts_given_by", "about_texts", ["given_by"])
    op.add_column("album_ratings", sa.Column("given_by", sa.String(32)))
    op.create_index("ix_album_ratings_given_by", "album_ratings", ["given_by"])


def downgrade() -> None:
    op.drop_index("ix_album_ratings_given_by", table_name="album_ratings")
    op.drop_column("album_ratings", "given_by")
    op.drop_index("ix_about_texts_given_by", table_name="about_texts")
    op.drop_column("about_texts", "given_by")
