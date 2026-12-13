"""What paired servers give each other beyond metadata, kind by kind (`peer_exchanges`):
whether it's taken from each one and given to it, what its summary says, and how what it
gave has checked out.

Revision ID: b3c0e6d4f2a9
Revises: a2b9d5c3e1f8
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "b3c0e6d4f2a9"
down_revision = "a2b9d5c3e1f8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "peer_exchanges",
        sa.Column(
            "peer_id",
            sa.Integer(),
            sa.ForeignKey("peers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.String(20), primary_key=True),
        sa.Column("take", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("give", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("summary_version", sa.String(64)),
        sa.Column("summary", sa.LargeBinary()),
        sa.Column("summary_hashes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("said", JSONB(), nullable=False, server_default="{}"),
        sa.Column("asked", JSONB(), nullable=False, server_default="{}"),
        sa.Column("taken", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("taken_at", sa.DateTime(timezone=True)),
        sa.Column("checked", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mismatches", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence", JSONB(), nullable=False, server_default="[]"),
        sa.Column("stopped_at", sa.DateTime(timezone=True)),
        sa.Column("problem", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("peer_exchanges")
