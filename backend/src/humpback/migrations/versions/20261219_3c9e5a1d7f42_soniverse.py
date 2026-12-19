"""`soniverse_points`: where each artist sits on a server's soniverse (humpback.soniverse).

Revision ID: 3c9e5a1d7f42
Revises: 8a4c6e2f1b07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "3c9e5a1d7f42"
down_revision = "8a4c6e2f1b07"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "soniverse_points",
        sa.Column(
            "library_id",
            sa.Integer(),
            sa.ForeignKey("libraries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("artist_item_key", sa.BigInteger(), nullable=False),
        *(sa.Column(name, sa.Float(), nullable=False) for name in ("x", "y", "z", "u", "v")),
        sa.Column("crowd3", sa.Float(), nullable=False),
        sa.Column("crowd2", sa.Float(), nullable=False),
        sa.Column("genre", sa.String(20), nullable=False),
        sa.Column("style", sa.String(100)),
        sa.PrimaryKeyConstraint("library_id", "artist_item_key"),
    )


def downgrade() -> None:
    op.drop_table("soniverse_points")
