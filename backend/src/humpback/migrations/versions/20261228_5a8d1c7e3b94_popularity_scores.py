"""How popular things are by every source: a score, and ListenBrainz's listeners as they are.

Revision ID: 5a8d1c7e3b94
Revises: 2f7c4e9a1b86
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5a8d1c7e3b94"
down_revision: str | None = "2f7c4e9a1b86"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tracks", sa.Column("listenbrainz", sa.BigInteger(), nullable=True))
    for table in ("tracks", "albums", "artists"):
        op.add_column(table, sa.Column("score", sa.REAL(), nullable=True))
    # ListenBrainz's numbers were multiplied and kept as popularity: they go.
    op.execute(
        """
        UPDATE tracks t SET popularity = NULL FROM network_filled f
        WHERE f.library_id = t.library_id AND f.item_key = t.item_key
          AND f.kind = 'popularity' AND f.given_by = 'listenbrainz'
        """
    )
    op.execute("DELETE FROM network_filled WHERE kind = 'popularity' AND given_by = 'listenbrainz'")
    for table, parent in (("albums", "album_item_key"), ("artists", "artist_item_key")):
        op.execute(
            f"""
            UPDATE {table} i SET popularity = NULL
            WHERE popularity IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM tracks t WHERE t.library_id = i.library_id
                  AND t.{parent} = i.item_key AND t.popularity IS NOT NULL)
            """  # noqa: S608 - fixed names
        )
    # Something to sort by until the worker has worked the scores out, within ten minutes: it
    # does where tracks have no place (humpback.sync.places).
    for table in ("tracks", "albums", "artists"):
        op.execute(
            f"""
            UPDATE {table} i SET score = 100 * r.share
            FROM (SELECT library_id, item_key,
                         percent_rank() OVER (PARTITION BY library_id ORDER BY popularity) AS share
                  FROM {table} WHERE popularity > 0) r
            WHERE i.library_id = r.library_id AND i.item_key = r.item_key
            """  # noqa: S608 - fixed table names
        )
    op.execute("UPDATE tracks SET place = NULL")


def downgrade() -> None:
    for table in ("artists", "albums", "tracks"):
        op.drop_column(table, "score")
    op.drop_column("tracks", "listenbrainz")
