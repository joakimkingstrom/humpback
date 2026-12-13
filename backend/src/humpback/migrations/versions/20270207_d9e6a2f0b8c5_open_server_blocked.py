"""A server of the open network an admin blocked: `open_servers.blocked_at`.

Blocked is stopped (nothing asked of it, nothing answered, what it gave taken out), but by
the admin's choice rather than by its answers, so it can be unblocked; and forgetting the
servers learnt of keeps the blocked ones.

Revision ID: d9e6a2f0b8c5
Revises: c8d5f1e9a7b4
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d9e6a2f0b8c5"
down_revision = "c8d5f1e9a7b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("open_servers", sa.Column("blocked_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("open_servers", "blocked_at")
