"""what the web app's processes share

The web app can run as several processes (WEB_WORKERS). What each kept in its own memory, and
has to be counted or taken in turn by all of them, moves here:

- `rate_gates`: the next moment a request may be made to an outside service that allows one
  every so often (MusicBrainz and the like), shared with the worker too;
- `share_links.bytes_day`, `bytes_today`: what a link has sent today, for its allowance;
- `share_visitors.opened_at`: when an opening of someone's last counted;
- `share_play_starts`: when someone last started a track on a link (a play is counted once a
  minute at most).

Revision ID: d1f6b3c8e479
Revises: c9e5a2b7d368
Create Date: 2026-12-05 23:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1f6b3c8e479"
down_revision: str | None = "c9e5a2b7d368"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rate_gates",
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("name"),
    )
    op.add_column("share_links", sa.Column("bytes_day", sa.Date(), nullable=True))
    op.add_column(
        "share_links",
        sa.Column("bytes_today", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.add_column(
        "share_visitors", sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_table(
        "share_play_starts",
        sa.Column("link_id", sa.Integer(), nullable=False),
        sa.Column("track", sa.Integer(), nullable=False),
        sa.Column("visitor", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["link_id"], ["share_links.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("link_id", "track", "visitor"),
    )


def downgrade() -> None:
    op.drop_table("share_play_starts")
    op.drop_column("share_visitors", "opened_at")
    op.drop_column("share_links", "bytes_today")
    op.drop_column("share_links", "bytes_day")
    op.drop_table("rate_gates")
