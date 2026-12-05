"""drop an index nothing uses

`ix_release_groups_mbid` (release groups by their own MusicBrainz id): 11 MB on a large
library, never scanned on a production database, and no query looks a release group up by
that column alone (they come by the artist's id, which the primary key leads with).

Revision ID: c9e5a2b7d368
Revises: b8d4f1a6c257
Create Date: 2026-12-05 22:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c9e5a2b7d368"
down_revision: str | None = "b8d4f1a6c257"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_release_groups_mbid", table_name="release_groups")


def downgrade() -> None:
    op.create_index("ix_release_groups_mbid", "release_groups", ["mbid"])
