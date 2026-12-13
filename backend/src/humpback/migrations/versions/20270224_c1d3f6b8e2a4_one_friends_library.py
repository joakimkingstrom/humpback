"""One friend's library on its own: the pairing a person has chosen to see alone
(`library_connections.shared_peer_id`).

Revision ID: c1d3f6b8e2a4
Revises: b9c2e5a7d1f3
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c1d3f6b8e2a4"
down_revision = "b9c2e5a7d1f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "library_connections",
        sa.Column(
            "shared_peer_id",
            sa.Integer(),
            sa.ForeignKey(
                "peers.id",
                ondelete="SET NULL",
                name="fk_library_connections_shared_peer_id_peers",
            ),
        ),
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_library_connections_shared_peer_id_peers", "library_connections", type_="foreignkey"
    )
    op.drop_column("library_connections", "shared_peer_id")
