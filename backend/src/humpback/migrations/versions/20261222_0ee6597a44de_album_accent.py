"""An album cover's accent (`album_colours.accent`): its liveliest colour, the most colourful
hue by how much of the cover has it, for the apps' colours from what's playing. The covers are
looked at again for it (cover_colours.METHOD 3).

Revision ID: 0ee6597a44de
Revises: 6b1e9d4c2f80
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0ee6597a44de"
down_revision = "6b1e9d4c2f80"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("album_colours", sa.Column("accent", sa.String(7), nullable=True))


def downgrade() -> None:
    op.drop_column("album_colours", "accent")
