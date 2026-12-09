"""sonic own dials

Dials the server's owner makes up (two named ends, taught by rounds), and each track's place
on them.

Revision ID: e7a1c3d5f802
Revises: d6f0b2c4e791
Create Date: 2026-12-10 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e7a1c3d5f802"
down_revision: str | None = "d6f0b2c4e791"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sonic_own_dials",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=16), nullable=False),
        sa.Column("low", sa.Text(), nullable=False),
        sa.Column("high", sa.Text(), nullable=False),
        sa.Column("low_artists", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("high_artists", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("low_examples", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("high_examples", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "state",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("server_id", "slug"),
    )
    op.add_column(
        "track_analyses",
        sa.Column("own", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("track_analyses", "own")
    op.drop_table("sonic_own_dials")
