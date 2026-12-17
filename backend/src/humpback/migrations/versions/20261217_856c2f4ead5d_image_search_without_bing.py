"""Forget the image searches kept so far: most came from Bing, which found pictures of
something else. The image search doesn't use Bing any more (searxng/settings.yml), so the
next search for each finds them again.

Revision ID: 856c2f4ead5d
Revises: f13ddf28a622
"""

from __future__ import annotations

from alembic import op

revision = "856c2f4ead5d"
down_revision = "f13ddf28a622"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM image_search_cache")


def downgrade() -> None:
    # (Nothing to bring back: they're found again when asked.)
    pass
