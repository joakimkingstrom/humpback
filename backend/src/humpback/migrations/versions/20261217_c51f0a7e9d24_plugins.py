"""`plugins`: sources other people describe (humpback.plugins); and room for a plugin's name
("plugin:<id>") where gigs and album ratings keep their source.

Revision ID: c51f0a7e9d24
Revises: 856c2f4ead5d
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c51f0a7e9d24"
down_revision = "856c2f4ead5d"
branch_labels = None
depends_on = None

WIDER = (("album_ratings", 24), ("live_shows", 16), ("live_seen", 16))


def upgrade() -> None:
    op.create_table(
        "plugins",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("manifest", postgresql.JSONB(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("origin", sa.String(8), nullable=False),
        sa.Column("origin_url", sa.Text()),
        sa.Column("on", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("key_enc", sa.Text()),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("asked_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.Text()),
        sa.Column("used_on", sa.Date()),
        sa.Column("used", sa.Integer(), server_default="0", nullable=False),
    )
    for table, _ in WIDER:
        op.alter_column(table, "source", type_=sa.String(48), existing_nullable=False)


def downgrade() -> None:
    op.execute("DELETE FROM album_ratings WHERE source LIKE 'plugin:%'")
    op.execute("DELETE FROM live_shows WHERE source LIKE 'plugin:%'")
    op.execute("DELETE FROM live_seen WHERE source LIKE 'plugin:%'")
    for table, size in WIDER:
        op.alter_column(table, "source", type_=sa.String(size), existing_nullable=False)
    op.drop_table("plugins")
