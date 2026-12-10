"""folder editing alone

"Allow changing files" is a music folder's own setting and nothing else: a library of
Humpback's own has no switch above its folders' any more. A folder's is on only where the
library's was too, and the library's row then says whether any of its folders' is.

Revision ID: a7c9e1b3d5f4
Revises: f5b7d9e1a3c2
Create Date: 2026-12-28 10:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a7c9e1b3d5f4"
down_revision: str | None = "f5b7d9e1a3c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE music_folders f SET tag_editing = f.tag_editing AND s.tag_editing
        FROM plex_servers s WHERE s.id = f.server_id
        """
    )


def downgrade() -> None:
    pass
