"""radio stations

Each person's radio stations (Play → Radios), and when the ready-made ones were given out
(plekstender.api.routes.radio).

Revision ID: e2b7c94d1a38
Revises: d81f3a6c2e95
Create Date: 2026-12-02 02:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e2b7c94d1a38"
down_revision: str | None = "d81f3a6c2e95"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "radio_stations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_server_id",
            sa.Integer(),
            sa.ForeignKey("user_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("picture", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("spec", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("rules", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ready_made", sa.String(length=16), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_radio_stations_user_server", "radio_stations", ["user_server_id"])
    op.add_column(
        "user_servers", sa.Column("stations_seeded_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("user_servers", "stations_seeded_at")
    op.drop_index("ix_radio_stations_user_server", table_name="radio_stations")
    op.drop_table("radio_stations")
