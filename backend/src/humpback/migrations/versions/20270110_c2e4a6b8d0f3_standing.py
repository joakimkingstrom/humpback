"""Earned trust: answers from servers of the open network, and how they checked out

Revision ID: c2e4a6b8d0f3
Revises: a1c3e5b7d9f2
Create Date: 2027-01-10 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c2e4a6b8d0f3"
down_revision: str | None = "a1c3e5b7d9f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name in ("taken", "checked", "mismatches", "checks_that_day"):
        op.add_column(
            "open_servers", sa.Column(name, sa.Integer(), nullable=False, server_default="0")
        )
    op.add_column("open_servers", sa.Column("check_day", sa.Date(), nullable=True))
    for name in ("ok_since", "stopped_at"):
        op.add_column("open_servers", sa.Column(name, sa.DateTime(timezone=True), nullable=True))
    op.add_column("open_servers", sa.Column("problem", sa.Text(), nullable=True))
    op.add_column(
        "open_servers",
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "open_servers",
        sa.Column("asked", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "open_claims",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column(
            "server",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pack", sa.String(64), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("key", "server", name="uq_open_claims"),
    )
    op.create_index("ix_open_claims_server", "open_claims", ["server"])


def downgrade() -> None:
    op.drop_table("open_claims")
    for name in (
        "asked", "evidence", "problem", "stopped_at", "ok_since", "check_day",
        "checks_that_day", "mismatches", "checked", "taken",
    ):  # fmt: skip
        op.drop_column("open_servers", name)
