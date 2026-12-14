"""What's still to be taken from a paired server: each kind's last run that went through
(`peer_exchanges.looked_at`) and what was still to be asked for then (`to_ask`), for how
a pairing is doing at a glance.

Revision ID: a7c2e5f9b1d4
Revises: f4a6c9e2b7d3
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a7c2e5f9b1d4"
down_revision = "f4a6c9e2b7d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("peer_exchanges", sa.Column("looked_at", sa.DateTime(timezone=True)))
    op.add_column("peer_exchanges", sa.Column("to_ask", sa.Integer()))


def downgrade() -> None:
    op.drop_column("peer_exchanges", "to_ask")
    op.drop_column("peer_exchanges", "looked_at")
