"""only mine

Someone with libraries shared with them can look at only their own server's music for a
while: the shared ones stay accepted, and are left out of what they see until switched back.

Revision ID: e5a7c9b1d3f8
Revises: d3f5b7c9e1a6
Create Date: 2027-01-01 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5a7c9b1d3f8"
down_revision: str | None = "d3f5b7c9e1a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_servers",
        sa.Column("without_shared", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("user_servers", "without_shared")
