"""mix tapes

A public link can be a mix tape or a burned CD: its songs, its look and its picture
(plekstender.sharing).

Revision ID: a7c3e91b4d58
Revises: f5c1a8e3b276
Create Date: 2026-12-02 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7c3e91b4d58"
down_revision: str | None = "f5c1a8e3b276"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("share_links", sa.Column("songs", postgresql.JSONB(), nullable=True))
    op.add_column("share_links", sa.Column("look", postgresql.JSONB(), nullable=True))
    op.add_column("share_links", sa.Column("picture", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column("share_links", "picture")
    op.drop_column("share_links", "look")
    op.drop_column("share_links", "songs")
