"""Lyrics and texts from plugins: who found a track's lyrics (`track_lyrics.source`, none for
LRCLIB), and room in `about_texts.source` for a plugin's name ("plugin:<id>").

Revision ID: 5e2a7c9d4b16
Revises: 3d7b5e9a1c42
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "5e2a7c9d4b16"
down_revision = "3d7b5e9a1c42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("track_lyrics", sa.Column("source", sa.String(48), nullable=True))
    op.alter_column("about_texts", "source", type_=sa.String(48), existing_nullable=False)


def downgrade() -> None:
    op.execute("DELETE FROM about_texts WHERE source LIKE 'plugin:%'")
    op.alter_column("about_texts", "source", type_=sa.String(24), existing_nullable=False)
    op.drop_column("track_lyrics", "source")
