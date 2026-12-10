"""tag change folder

A change to a file names the music folder its path is under, so a change with no file of
its own (a picture beside the music, a lyrics file, a file that moves) is made in the right
folder of a library that has several.

Revision ID: e3a5c7d9f1b8
Revises: d1f3a5b7c9e6
Create Date: 2026-12-26 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e3a5c7d9f1b8"
down_revision: str | None = "d1f3a5b7c9e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tag_changes", sa.Column("folder_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_tag_changes_folder_id_music_folders"),
        "tag_changes",
        "music_folders",
        ["folder_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # (A library of our own has had one folder until now: every change was made in it.)
    op.execute(
        """
        UPDATE tag_changes c SET folder_id = f.id
        FROM tag_change_sets s JOIN music_folders f ON f.server_id = s.server_id
        WHERE s.id = c.change_set_id
        """
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_tag_changes_folder_id_music_folders"), "tag_changes", type_="foreignkey"
    )
    op.drop_column("tag_changes", "folder_id")
