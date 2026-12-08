"""track instruments

Which instruments are heard in each analysed track, in what share of it and where.

Revision ID: c5e9a1b3d680
Revises: b4d8f0a2c579
Create Date: 2026-12-09 22:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5e9a1b3d680"
down_revision: str | None = "b4d8f0a2c579"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "track_instruments",
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("audio_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("share", sa.Float(), nullable=False),
        sa.Column("peak", sa.Float(), nullable=False),
        sa.Column("along", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["server_id"], ["plex_servers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("server_id", "audio_id", "name"),
    )
    op.create_index(
        "ix_track_instruments_name", "track_instruments", ["server_id", "name", "share"]
    )


def downgrade() -> None:
    op.drop_index("ix_track_instruments_name", table_name="track_instruments")
    op.drop_table("track_instruments")
