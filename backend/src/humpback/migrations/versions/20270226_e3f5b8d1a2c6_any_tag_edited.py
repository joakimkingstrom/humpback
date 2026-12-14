"""Any tag can be edited, by its own key ("other:TXXX:REPLAYGAIN_TRACK_GAIN"): the change's
field is longer.

Revision ID: e3f5b8d1a2c6
Revises: d2e4a7c9f1b5
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e3f5b8d1a2c6"
down_revision = "d2e4a7c9f1b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("tag_changes", "field", type_=sa.String(260), existing_type=sa.String(32))


def downgrade() -> None:
    op.alter_column("tag_changes", "field", type_=sa.String(32), existing_type=sa.String(260))
