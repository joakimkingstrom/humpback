"""Server stats: `server_samples`, `stream_use` and `now_playing`.

Revision ID: 5a8c3e1f7b24
Revises: 9d2e7b4c1a63
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5a8c3e1f7b24"
down_revision = "9d2e7b4c1a63"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "server_samples",
        sa.Column("at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("part", sa.String(16), primary_key=True),
        sa.Column("cpu", sa.Float()),
        sa.Column("memory", sa.BigInteger()),
        sa.Column("memory_total", sa.BigInteger()),
        sa.Column("sent", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("requests", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("typical_ms", sa.Float()),
        sa.Column("slow_ms", sa.Float()),
        sa.Column("open", sa.Integer()),
        sa.Column("connections", sa.Integer()),
        sa.Column("total", sa.BigInteger()),
        sa.Column("note", sa.Text()),
    )
    op.create_table(
        "stream_use",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("bytes", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "now_playing",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("player", sa.String(80), primary_key=True),
        sa.Column("library_id", sa.Integer(), sa.ForeignKey("libraries.id", ondelete="CASCADE")),
        sa.Column("item_key", sa.BigInteger()),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("position_ms", sa.BigInteger(), nullable=False),
        sa.Column("duration_ms", sa.BigInteger()),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("streams", postgresql.JSONB(), nullable=False),
        sa.Column("client", sa.Text()),
        sa.Column("subsonic", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("address", sa.String(64)),
        sa.Column("network", sa.String(8)),
        sa.Column("location", sa.Text()),
        sa.Column("country_code", sa.String(2)),
    )


def downgrade() -> None:
    op.drop_table("now_playing")
    op.drop_table("stream_use")
    op.drop_table("server_samples")
