"""playlist images

Presets for playlist images, per server (made by its owner), and each playlist's choice of
image (plekstender.playlists.artwork, plekstender.playlists.images).

Revision ID: 8d2e4b6a1c93
Revises: 6a1f3c9e2b47
Create Date: 2026-11-29 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8d2e4b6a1c93"
down_revision: str | None = "6a1f3c9e2b47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "playlist_art_presets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("style", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("for_gigs", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_playlist_art_presets_server", "playlist_art_presets", ["server_id"])
    op.add_column(
        "playlists",
        sa.Column(
            "art",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("playlists", "art")
    op.drop_index("ix_playlist_art_presets_server", table_name="playlist_art_presets")
    op.drop_table("playlist_art_presets")
