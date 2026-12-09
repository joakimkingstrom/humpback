"""sonic rounds

The two listening tests that decide whether our own sonic analysis is good enough: "which
follows better?" (Plex's pick against ours, blind) and "which is heavier?" (which teaches the
soft-to-heavy dial).

Revision ID: e1a5c7d9f246
Revises: d0f4b6c8e135
Create Date: 2026-12-08 21:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e1a5c7d9f246"
down_revision: str | None = "d0f4b6c8e135"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sonic_follow_rounds",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("plex_key", sa.BigInteger(), nullable=False),
        sa.Column("ours_key", sa.BigInteger(), nullable=False),
        sa.Column("plex_first", sa.Boolean(), nullable=False),
        sa.Column("genres", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("choice", sa.String(length=16), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sonic_follow_rounds_user", "sonic_follow_rounds", ["user_id", "server_id"])
    op.create_table(
        "sonic_heavier_rounds",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("a_key", sa.BigInteger(), nullable=False),
        sa.Column("b_key", sa.BigInteger(), nullable=False),
        sa.Column("a_audio", sa.Text(), nullable=False),
        sa.Column("b_audio", sa.Text(), nullable=False),
        sa.Column("choice", sa.String(length=16), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sonic_heavier_rounds_user", "sonic_heavier_rounds", ["user_id", "server_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_sonic_heavier_rounds_user", table_name="sonic_heavier_rounds")
    op.drop_table("sonic_heavier_rounds")
    op.drop_index("ix_sonic_follow_rounds_user", table_name="sonic_follow_rounds")
    op.drop_table("sonic_follow_rounds")
