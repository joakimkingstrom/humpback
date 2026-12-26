"""My library: a person's own part of the server's library, as a rule and what it comes to.

Revision ID: 7f3a1c9e5b42
Revises: 2d7b9f4c6e18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "7f3a1c9e5b42"
down_revision = "2d7b9f4c6e18"
branch_labels = None
depends_on = None


def _whose() -> list[sa.Column[int]]:
    return [
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "library_id",
            sa.Integer(),
            sa.ForeignKey("libraries.id", ondelete="CASCADE"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "my_libraries",
        *_whose(),
        sa.Column("rule", JSONB(), nullable=False),
        sa.Column("radio_degrees", sa.SmallInteger(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("user_id", "library_id"),
    )
    op.create_table(
        "my_library_artists",
        *_whose(),
        sa.Column("artist_item_key", sa.BigInteger(), nullable=False),
        sa.Column("beyond", sa.SmallInteger(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "library_id", "artist_item_key"),
    )
    for name in ("my_library_made", "my_library_on"):
        op.add_column(
            "library_connections",
            sa.Column(name, sa.Boolean(), server_default=sa.text("false"), nullable=False),
        )


def downgrade() -> None:
    op.drop_column("library_connections", "my_library_on")
    op.drop_column("library_connections", "my_library_made")
    op.drop_table("my_library_artists")
    op.drop_table("my_libraries")
