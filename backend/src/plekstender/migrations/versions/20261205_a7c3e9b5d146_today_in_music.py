"""today in music

What's kept for Play's "Today in music" widget: Wikipedia's music events and Wikidata's music
films by day of the year, the charts' number ones, artists' birthdays and the like, and when
each was last fetched.

Revision ID: a7c3e9b5d146
Revises: f6a1b8c2d935
Create Date: 2026-12-05 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7c3e9b5d146"
down_revision: str | None = "f6a1b8c2d935"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "today_pages",
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("day", sa.String(5), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("source", "day"),
    )
    op.create_table(
        "today_checks",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "number_ones",
        sa.Column("chart", sa.String(16), nullable=False),
        sa.Column("starts", sa.Date(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("artist", sa.Text(), nullable=False),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("page", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("chart", "starts"),
    )
    op.create_table(
        "artist_days",
        sa.Column("mbid", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("month_day", sa.String(5), nullable=False),
        sa.PrimaryKeyConstraint("mbid", "kind"),
    )
    op.create_index("ix_artist_days_month_day", "artist_days", ["month_day"])
    op.create_table(
        "artist_day_checks",
        sa.Column("mbid", sa.String(36), nullable=False),
        sa.Column("source", sa.String(16), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("mbid"),
    )


def downgrade() -> None:
    op.drop_table("artist_day_checks")
    op.drop_index("ix_artist_days_month_day", table_name="artist_days")
    op.drop_table("artist_days")
    op.drop_table("number_ones")
    op.drop_table("today_checks")
    op.drop_table("today_pages")
