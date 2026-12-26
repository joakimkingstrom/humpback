"""Each player's queue and its place there (`now_playing.queue_id`, `item_id`): to carry on
from one player on another.

Revision ID: e4a7c2d9b153
Revises: b81f4c2a9e57
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e4a7c2d9b153"
down_revision = "b81f4c2a9e57"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("now_playing", sa.Column("queue_id", sa.BigInteger(), nullable=True))
    op.add_column("now_playing", sa.Column("item_id", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("now_playing", "item_id")
    op.drop_column("now_playing", "queue_id")
