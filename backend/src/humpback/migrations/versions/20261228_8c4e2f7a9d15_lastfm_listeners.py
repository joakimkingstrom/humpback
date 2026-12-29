"""Last.fm's listeners, asked of Last.fm itself, apart from those servers share.

Revision ID: 8c4e2f7a9d15
Revises: 5a8d1c7e3b94
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8c4e2f7a9d15"
down_revision: str | None = "5a8d1c7e3b94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("lastfm", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.execute("DELETE FROM artist_counts WHERE source = 'lastfm'")
    op.drop_column("tracks", "lastfm")
