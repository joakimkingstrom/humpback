"""An index on `listens.duplicate_of`: deleting a play checks whether another play is a
duplicate of it, and without one each check read the whole table (a few hundred thousand
plays deleted took hours). The duplicate checks look plays up by it too.

Revision ID: 0880ed5aafb0
Revises: b5d9f3a7c2e4
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0880ed5aafb0"
down_revision = "b5d9f3a7c2e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_listens_duplicate_of",
        "listens",
        ["duplicate_of"],
        postgresql_where=sa.text("duplicate_of IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_listens_duplicate_of", table_name="listens")
