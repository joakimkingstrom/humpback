"""mixes

Mix tapes and CDs kept to come back to (Play → Playlists → Your mix tapes).

Revision ID: d4a8f2c6b913
Revises: c9f1b7e3a5d2
Create Date: 2026-12-03 01:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4a8f2c6b913"
down_revision: str | None = "c9f1b7e3a5d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mixes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_server_id",
            sa.Integer(),
            sa.ForeignKey("user_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("look", postgresql.JSONB(), nullable=False),
        sa.Column("songs", postgresql.JSONB(), nullable=False),
        sa.Column(
            "playlist_id",
            sa.Integer(),
            sa.ForeignKey("playlists.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("picture", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_mixes_user_server", "mixes", ["user_server_id"])


def downgrade() -> None:
    op.drop_index("ix_mixes_user_server", table_name="mixes")
    op.drop_table("mixes")
