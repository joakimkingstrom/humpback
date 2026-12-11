"""Metadata a paired server passes on from the server that made it: who made it, and
since when the paired server has had it

Revision ID: f9b1d3e5a7c6
Revises: e7a9c1d3f5b4
Create Date: 2027-01-08 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f9b1d3e5a7c6"
down_revision: str | None = "e7a9c1d3f5b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("claims", sa.Column("maker", sa.String(32), nullable=True))
    op.add_column("claims", sa.Column("held_since", sa.DateTime(timezone=True), nullable=True))
    op.add_column("claim_packs", sa.Column("public_key", sa.String(64), nullable=True))
    # The packs already here were made by the servers that gave them.
    op.execute(
        "UPDATE claim_packs SET public_key = peers.public_key FROM peers "
        "WHERE peers.key_id = claim_packs.key_id"
    )


def downgrade() -> None:
    op.drop_column("claim_packs", "public_key")
    op.drop_column("claims", "held_since")
    op.drop_column("claims", "maker")
