"""music requests

Requests for music (and albums people added themselves, within limits), and what each person
may do, where it differs from the default (plekstender.music_requests).

Revision ID: b7e3d1f8a254
Revises: 8d2e4b6a1c93
Create Date: 2026-11-29 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7e3d1f8a254"
down_revision: str | None = "8d2e4b6a1c93"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "music_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("mbid", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("artist", sa.String(length=500), nullable=True),
        sa.Column("release_kind", sa.String(length=16), nullable=True),
        sa.Column("tracks", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("reply", sa.Text(), nullable=True),
        sa.Column("direct", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("lidarr_id", sa.Integer(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "decided_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_music_requests_user", "music_requests", ["user_id", "created_at"])
    op.create_index("ix_music_requests_status", "music_requests", ["status"])
    op.add_column(
        "users",
        sa.Column("music_permission", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "music_permission")
    op.drop_index("ix_music_requests_status", table_name="music_requests")
    op.drop_index("ix_music_requests_user", table_name="music_requests")
    op.drop_table("music_requests")
