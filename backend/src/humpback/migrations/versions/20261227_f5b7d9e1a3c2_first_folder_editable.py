"""first folder editable

"Allow changing files" is each music folder's own switch now, under the library's. The
folder a library had already is one whose files can be changed (when the library's switch
is on, as before); one added since is read only until it's allowed.

Revision ID: f5b7d9e1a3c2
Revises: e3a5c7d9f1b8
Create Date: 2026-12-27 10:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f5b7d9e1a3c2"
down_revision: str | None = "e3a5c7d9f1b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE music_folders f SET tag_editing = true
        WHERE f.id = (
            SELECT o.id FROM music_folders o WHERE o.server_id = f.server_id
            ORDER BY o.position, o.id LIMIT 1
        )
        """
    )


def downgrade() -> None:
    pass
