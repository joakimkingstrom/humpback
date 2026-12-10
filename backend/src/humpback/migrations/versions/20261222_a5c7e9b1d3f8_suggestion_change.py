"""suggestion change

What kind of change a metadata suggestion is (adds, more, changes), so the ones that only
add can be decided as one.

Revision ID: a5c7e9b1d3f8
Revises: f3b5d7e9a1c6
Create Date: 2026-12-22 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a5c7e9b1d3f8"
down_revision: str | None = "f3b5d7e9a1c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "metadata_suggestions",
        sa.Column("change", sa.String(10), server_default="changes", nullable=False),
    )
    op.create_index(
        "ix_metadata_suggestions_group",
        "metadata_suggestions",
        ["state", "field", "change", "peer_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_metadata_suggestions_group", "metadata_suggestions")
    op.drop_column("metadata_suggestions", "change")
