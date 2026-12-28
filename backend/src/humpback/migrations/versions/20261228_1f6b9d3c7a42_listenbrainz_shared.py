"""How popular recordings are over the open network, by source: ListenBrainz's as well.

Revision ID: 1f6b9d3c7a42
Revises: 8c4e2f7a9d15
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1f6b9d3c7a42"
down_revision: str | None = "8c4e2f7a9d15"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "network_popularity",
        sa.Column("source", sa.String(16), nullable=False, server_default="popularity"),
    )
    op.drop_constraint("pk_network_popularity", "network_popularity", type_="primary")
    op.create_primary_key(
        "pk_network_popularity", "network_popularity", ["mbid", "server", "source"]
    )


def downgrade() -> None:
    op.execute("DELETE FROM network_popularity WHERE source <> 'popularity'")
    op.execute(
        """
        UPDATE tracks t SET listenbrainz = NULL FROM network_filled f
        WHERE f.library_id = t.library_id AND f.item_key = t.item_key
          AND f.kind = 'listenbrainz'
        """
    )
    op.execute("DELETE FROM network_filled WHERE kind = 'listenbrainz'")
    op.drop_constraint("pk_network_popularity", "network_popularity", type_="primary")
    op.create_primary_key("pk_network_popularity", "network_popularity", ["mbid", "server"])
    op.drop_column("network_popularity", "source")
