"""sonic dials

A second dial, calm to energetic, taught by the same rounds as soft to heavy (each round says
which dial it's for); and every analysed track's place on each dial, with how the dials stood
when the places were worked out.

Revision ID: a3c7e9f1b468
Revises: f2b6d8e0a357
Create Date: 2026-12-09 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a3c7e9f1b468"
down_revision: str | None = "f2b6d8e0a357"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sonic_heavier_rounds",
        sa.Column("dial", sa.String(length=16), server_default="heavy", nullable=False),
    )
    op.add_column("track_analyses", sa.Column("heavy", sa.Float(), nullable=True))
    op.add_column("track_analyses", sa.Column("energy", sa.Float(), nullable=True))
    op.add_column(
        "sonic_imports",
        sa.Column(
            "dials",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("sonic_imports", "dials")
    op.drop_column("track_analyses", "energy")
    op.drop_column("track_analyses", "heavy")
    op.drop_column("sonic_heavier_rounds", "dial")
