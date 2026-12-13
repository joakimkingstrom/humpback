"""Proof that a server of the open network lies: two packs it signed giving different
answers to one lookup (`open_proofs`).

Revision ID: a8b1d4f6c9e0
Revises: f7a0c3e5b8d9
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a8b1d4f6c9e0"
down_revision = "f7a0c3e5b8d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "open_proofs",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "maker",
            sa.String(32),
            sa.ForeignKey("open_servers.key_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("pack_a", sa.String(64), nullable=False),
        sa.Column("pack_b", sa.String(64), nullable=False),
        sa.Column(
            "found_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("heard_from", sa.String(32)),
        sa.UniqueConstraint("maker", "key", name="uq_open_proofs"),
    )
    op.create_index("ix_open_proofs_maker", "open_proofs", ["maker"])


def downgrade() -> None:
    op.drop_index("ix_open_proofs_maker", "open_proofs")
    op.drop_table("open_proofs")
