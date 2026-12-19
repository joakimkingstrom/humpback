"""`own_queues`: what plays a queue (a station, or a DJ on anything), who put each item in
it, and where the bridge found two already close enough (humpback.player.queue_djs).

Revision ID: 8a4c6e2f1b07
Revises: 5d0e2b7a9c31
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "8a4c6e2f1b07"
down_revision = "5d0e2b7a9c31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("own_queues", sa.Column("station", postgresql.JSONB(none_as_null=True)))
    op.add_column("own_queues", sa.Column("dj", sa.String(20)))
    for name, empty in (("marks", "{}"), ("close", "[]"), ("dj_done", "[]")):
        op.add_column(
            "own_queues",
            sa.Column(
                name,
                postgresql.JSONB(),
                server_default=sa.text(f"'{empty}'::jsonb"),
                nullable=False,
            ),
        )


def downgrade() -> None:
    for name in ("dj_done", "close", "marks", "dj", "station"):
        op.drop_column("own_queues", name)
