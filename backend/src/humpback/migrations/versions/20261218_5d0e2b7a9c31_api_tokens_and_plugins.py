"""Join the two migrations made side by side on 17 December: API tokens (#90) and plugins
(#91) both follow 856c2f4ead5d. Nothing changes here; it only makes them one line again.

Revision ID: 5d0e2b7a9c31
Revises: 3b7e91c4d2a8, c51f0a7e9d24
"""

from __future__ import annotations

revision = "5d0e2b7a9c31"
down_revision = ("3b7e91c4d2a8", "c51f0a7e9d24")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
