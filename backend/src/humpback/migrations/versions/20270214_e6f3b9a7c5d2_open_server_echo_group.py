"""The network a server reached through an echo connects from, as the echo tells it apart
(`open_servers.echo_group`): for telling whether servers are unrelated.

Revision ID: e6f3b9a7c5d2
Revises: d5e2a8f6b4c1
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e6f3b9a7c5d2"
down_revision = "d5e2a8f6b4c1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("open_servers", sa.Column("echo_group", sa.String(64)))


def downgrade() -> None:
    op.drop_column("open_servers", "echo_group")
