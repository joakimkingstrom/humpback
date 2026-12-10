"""metadata claims

What sources answered, kept with where it came from; what paired servers passed on, in the
packs they signed; what's offered for review; and which paired server a country or a band's
members came from.

Revision ID: e1a3c5d7f9b4
Revises: d9f1b3c5e7a2
Create Date: 2026-12-20 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e1a3c5d7f9b4"
down_revision: str | None = "d9f1b3c5e7a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "claims",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("asked", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_hash", sa.String(64), nullable=True),
        sa.Column(
            "peer_id", sa.Integer(), sa.ForeignKey("peers.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("pack", sa.String(64), nullable=True),
        sa.Column("spot", sa.String(10), nullable=True),
        sa.Column("spot_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_claims_own", "claims", ["key"], unique=True, postgresql_where=sa.text("peer_id IS NULL")
    )
    op.create_index(
        "uq_claims_peer",
        "claims",
        ["key", "peer_id"],
        unique=True,
        postgresql_where=sa.text("peer_id IS NOT NULL"),
    )
    op.create_index(
        "ix_claims_check", "claims", ["peer_id"], postgresql_where=sa.text("spot = 'due'")
    )
    op.create_table(
        "claim_packs",
        sa.Column("hash", sa.String(64), primary_key=True),
        sa.Column(
            "peer_id", sa.Integer(), sa.ForeignKey("peers.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("peer_name", sa.String(120), nullable=False),
        sa.Column("key_id", sa.String(32), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("claims", sa.Integer(), nullable=False),
        sa.Column("flagged", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "peer_metadata",
        sa.Column(
            "peer_id", sa.Integer(), sa.ForeignKey("peers.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("take", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("summary_version", sa.String(64), nullable=True),
        sa.Column("summary", sa.LargeBinary(), nullable=True),
        sa.Column("summary_hashes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("taken", sa.Integer(), server_default="0", nullable=False),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked", sa.Integer(), server_default="0", nullable=False),
        sa.Column("mismatches", sa.Integer(), server_default="0", nullable=False),
        sa.Column("evidence", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("problem", sa.Text(), nullable=True),
    )
    op.create_table(
        "metadata_suggestions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "server_id",
            sa.Integer(),
            sa.ForeignKey("plex_servers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rating_key", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("field", sa.String(20), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("was", postgresql.JSONB(), nullable=False),
        sa.Column(
            "peer_id", sa.Integer(), sa.ForeignKey("peers.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "uq_metadata_suggestions",
        "metadata_suggestions",
        ["server_id", "rating_key", "field"],
        unique=True,
    )
    op.create_index("ix_metadata_suggestions_state", "metadata_suggestions", ["state", "field"])
    for table in ("artist_areas", "band_members"):
        op.add_column(
            table,
            sa.Column(
                "peer_id",
                sa.Integer(),
                sa.ForeignKey("peers.id", ondelete="CASCADE"),
                nullable=True,
            ),
        )


def downgrade() -> None:
    for table in ("band_members", "artist_areas"):
        op.drop_column(table, "peer_id")
    op.drop_table("metadata_suggestions")
    op.drop_table("peer_metadata")
    op.drop_table("claim_packs")
    op.drop_table("claims")
