"""sonic hear rounds

"Is it there?": ten seconds of a track, an instrument, and whether the listener heard it.

Revision ID: d6f0b2c4e791
Revises: c5e9a1b3d680
Create Date: 2026-12-09 23:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d6f0b2c4e791"
down_revision: str | None = "c5e9a1b3d680"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sonic_hear_rounds",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("audio_id", sa.Text(), nullable=False),
        sa.Column("at", sa.Integer(), nullable=False),
        sa.Column("guess", sa.SmallInteger(), nullable=False),
        sa.Column("heard", sa.Boolean(), nullable=True),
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
        "ix_sonic_hear_rounds_user", "sonic_hear_rounds", ["user_id", "server_id", "name"]
    )


def downgrade() -> None:
    op.drop_index("ix_sonic_hear_rounds_user", table_name="sonic_hear_rounds")
    op.drop_table("sonic_hear_rounds")
