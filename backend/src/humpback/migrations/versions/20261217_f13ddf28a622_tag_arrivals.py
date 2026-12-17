"""`tag_arrivals` and `music_folders.tag_arrivals`: files that arrive in a music folder whose
arrivals are tagged with their MusicBrainz release's tags (humpback.tags.arrivals).

Revision ID: f13ddf28a622
Revises: 8e4c2a6f1d9b
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f13ddf28a622"
down_revision = "8e4c2a6f1d9b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "music_folders",
        sa.Column("tag_arrivals", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_table(
        "tag_arrivals",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "library_id",
            sa.Integer(),
            sa.ForeignKey("libraries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "folder_id",
            sa.Integer(),
            sa.ForeignKey("music_folders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column(
            "found_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("state", sa.String(8), nullable=False),
        sa.Column("album_key", sa.BigInteger()),
        sa.Column("release_id", sa.String(36)),
        sa.Column("source", sa.String(8)),
        sa.Column("note", sa.Text()),
        sa.Column(
            "change_set_id",
            sa.BigInteger(),
            sa.ForeignKey("tag_change_sets.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("folder_id", "path"),
    )
    op.create_index("ix_tag_arrivals_state", "tag_arrivals", ["library_id", "state"])


def downgrade() -> None:
    op.drop_index("ix_tag_arrivals_state", table_name="tag_arrivals")
    op.drop_table("tag_arrivals")
    op.drop_column("music_folders", "tag_arrivals")
