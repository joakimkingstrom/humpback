"""What paired servers say about what no source can be asked about (`friend_words`), and
who filled what the network or a paired server filled (`network_filled.given_by`).

Revision ID: c4d1f7e5a3b0
Revises: b3c0e6d4f2a9
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c4d1f7e5a3b0"
down_revision = "b3c0e6d4f2a9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "friend_words",
        sa.Column(
            "peer_id",
            sa.Integer(),
            sa.ForeignKey("peers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("key", sa.String(120), primary_key=True),
        sa.Column("value", JSONB(), nullable=False),
        sa.Column(
            "got_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_friend_words_key", "friend_words", ["key"])
    op.add_column("network_filled", sa.Column("given_by", sa.String(32)))
    op.create_index("ix_network_filled_given_by", "network_filled", ["given_by"])


def downgrade() -> None:
    op.drop_index("ix_network_filled_given_by", table_name="network_filled")
    op.drop_column("network_filled", "given_by")
    op.drop_index("ix_friend_words_key", table_name="friend_words")
    op.drop_table("friend_words")
