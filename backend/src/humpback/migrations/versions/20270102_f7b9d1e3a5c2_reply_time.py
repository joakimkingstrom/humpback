"""reply time

How quickly a paired server answers this one's requests (a running average, in
milliseconds), so a library shared from a server that's slow to reach can say so.

Revision ID: f7b9d1e3a5c2
Revises: e5a7c9b1d3f8
Create Date: 2027-01-02 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7b9d1e3a5c2"
down_revision: str | None = "e5a7c9b1d3f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("peers", sa.Column("reply_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("peers", "reply_ms")
