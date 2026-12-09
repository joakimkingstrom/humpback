"""track analyses

What humpback-sonic worked out about each track (which audio it is, its measurements and styles),
copied from its results file, and the worker's last look at that file for each server.

Revision ID: d0f4b6c8e135
Revises: c9e3a5b7d024
Create Date: 2026-12-08 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d0f4b6c8e135"
down_revision: str | None = "c9e3a5b7d024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "track_analyses",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("audio_id", sa.Text(), nullable=False),
        sa.Column("measures", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("styles", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("server_id", "rating_key"),
    )
    op.create_index("ix_track_analyses_audio_id", "track_analyses", ["audio_id"])
    op.create_table(
        "sonic_imports",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("file_changed", sa.Float(), nullable=True),
        sa.Column("analysis_version", sa.Integer(), nullable=False),
        sa.Column("in_file", sa.Integer(), nullable=False),
        sa.Column("unreadable", sa.Integer(), nullable=False),
        sa.Column("tracks", sa.Integer(), nullable=False),
        sa.Column("matched", sa.Integer(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("server_id"),
    )


def downgrade() -> None:
    op.drop_table("sonic_imports")
    op.drop_index("ix_track_analyses_audio_id", table_name="track_analyses")
    op.drop_table("track_analyses")
