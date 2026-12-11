"""Each folder inside a music folder with its date as last seen: a look at the folders alone
tells which have changed

Revision ID: d5f7b9c1e3a2
Revises: c3e5a7b9d1f8
Create Date: 2027-01-06 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5f7b9c1e3a2"
down_revision: str | None = "c3e5a7b9d1f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "music_dirs",
        sa.Column(
            "folder_id",
            sa.Integer(),
            sa.ForeignKey("music_folders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("mtime", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("folder_id", "path"),
    )


def downgrade() -> None:
    op.drop_table("music_dirs")
