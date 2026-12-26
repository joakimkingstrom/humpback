"""New arrivals on an album someone had played or rated: left as they are, not to check.

Revision ID: f3c8a1e6d290
Revises: e4a7c2d9b153
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f3c8a1e6d290"
down_revision = "e4a7c2d9b153"
branch_labels = None
depends_on = None

OLD = "Its tracks have been played or rated here, so it isn't tagged by itself."
NEW = "Played or rated here: left as it is."


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE tag_arrivals SET state = 'left', note = :new, updated_at = now() "
            "WHERE state = 'check' AND note = :old"
        ),
        {"old": OLD, "new": NEW},
    )
    # The admins' notification, when nothing's left to check now (else the next run
    # counts again).
    bind.execute(
        sa.text(
            "UPDATE notifications SET resolved_at = now(), updated_at = now() "
            "WHERE key = 'stuck:arrivals' AND resolved_at IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM tag_arrivals WHERE state = 'check')"
        )
    )


def downgrade() -> None:
    op.get_bind().execute(
        sa.text("UPDATE tag_arrivals SET state = 'check', note = :old WHERE state = 'left'"),
        {"old": OLD},
    )
