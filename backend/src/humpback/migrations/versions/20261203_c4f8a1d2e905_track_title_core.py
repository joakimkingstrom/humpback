"""Tracks: the title without any bracketed or dashed suffix (title_core), so every version of a
song can be found with the artist (the Tracks page lists each song once).

Revision ID: c4f8a1d2e905
Revises: b6e2d9a4c731
Create Date: 2026-12-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from plekstender.sync.parse import core_title

revision: str = "c4f8a1d2e905"
down_revision: str | None = "b6e2d9a4c731"
branch_labels = None
depends_on = None

BATCH = 5000


def upgrade() -> None:
    op.add_column("tracks", sa.Column("title_core", sa.Text(), nullable=True))
    # (Filled here for the library already mirrored; each sync keeps it up to date.)
    bind = op.get_bind()
    tracks = sa.table(
        "tracks",
        sa.column("server_id", sa.Integer),
        sa.column("rating_key", sa.BigInteger),
        sa.column("title", sa.Text),
        sa.column("title_core", sa.Text),
    )
    last: tuple[int, int] = (-1, -1)
    while True:
        rows = bind.execute(
            sa.select(tracks.c.server_id, tracks.c.rating_key, tracks.c.title)
            .where(sa.tuple_(tracks.c.server_id, tracks.c.rating_key) > sa.tuple_(*last))
            .order_by(tracks.c.server_id, tracks.c.rating_key)
            .limit(BATCH)
        ).all()
        if not rows:
            break
        bind.execute(
            tracks.update()
            .where(
                tracks.c.server_id == sa.bindparam("s"),
                tracks.c.rating_key == sa.bindparam("k"),
            )
            .values(title_core=sa.bindparam("c")),
            [{"s": s, "k": k, "c": core_title(t or "")} for s, k, t in rows],
        )
        last = (rows[-1][0], rows[-1][1])
    op.create_index("ix_tracks_versions", "tracks", ["server_id", "artist_key", "title_core"])


def downgrade() -> None:
    op.drop_index("ix_tracks_versions", table_name="tracks")
    op.drop_column("tracks", "title_core")
