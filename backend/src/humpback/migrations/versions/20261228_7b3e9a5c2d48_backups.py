"""Backups made in the app

Revision ID: 7b3e9a5c2d48
Revises: 1f6b9d3c7a42
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "7b3e9a5c2d48"
down_revision = "1f6b9d3c7a42"
branch_labels = None
depends_on = None


def upgrade() -> None:
    at = sa.DateTime(timezone=True)
    op.create_table(
        "backups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("folder", sa.Text(), nullable=True),
        sa.Column("covers", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("sonic", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("scheduled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("step", sa.String(length=16), nullable=True),
        sa.Column("done", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("total", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", at, server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", at, nullable=True),
        sa.Column("finished_at", at, nullable=True),
        sa.Column("updated_at", at, server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("backups")
