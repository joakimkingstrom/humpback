"""Song covers: the original keyed as tracks are (artist_key, title_norm), so the library's
originals of its covers can be found (Tracks → Covers → Only originals).

Revision ID: a8d3f6b2c417
Revises: f2a7c1e9b305
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from plekstender.sync.parse import normalise_artist, normalise_title

revision: str = "a8d3f6b2c417"
down_revision: str | None = "f2a7c1e9b305"
branch_labels = None
depends_on = None

BATCH = 5000


def upgrade() -> None:
    op.add_column("song_covers", sa.Column("original_artist_key", sa.Text(), nullable=True))
    op.add_column("song_covers", sa.Column("original_title_norm", sa.Text(), nullable=True))
    # (Filled here for the covers already found; each lookup keeps it up to date.)
    bind = op.get_bind()
    covers = sa.table(
        "song_covers",
        sa.column("artist_key", sa.Text),
        sa.column("title_norm", sa.Text),
        sa.column("status", sa.String),
        sa.column("original_artist", sa.Text),
        sa.column("original_title", sa.Text),
        sa.column("original_artist_key", sa.Text),
        sa.column("original_title_norm", sa.Text),
    )
    last: tuple[str, str] = ("", "")
    while True:
        rows = bind.execute(
            sa.select(
                covers.c.artist_key,
                covers.c.title_norm,
                covers.c.original_artist,
                covers.c.original_title,
            )
            .where(
                covers.c.status == "cover",
                covers.c.original_artist.is_not(None),
                covers.c.original_title.is_not(None),
                sa.tuple_(covers.c.artist_key, covers.c.title_norm) > sa.tuple_(*last),
            )
            .order_by(covers.c.artist_key, covers.c.title_norm)
            .limit(BATCH)
        ).all()
        if not rows:
            break
        bind.execute(
            covers.update()
            .where(
                covers.c.artist_key == sa.bindparam("a"),
                covers.c.title_norm == sa.bindparam("t"),
            )
            .values(original_artist_key=sa.bindparam("oa"), original_title_norm=sa.bindparam("ot")),
            [
                {"a": a, "t": t, "oa": normalise_artist(oa), "ot": normalise_title(ot)}
                for a, t, oa, ot in rows
            ],
        )
        last = (rows[-1][0], rows[-1][1])
    op.create_index(
        "ix_song_covers_original", "song_covers", ["original_artist_key", "original_title_norm"]
    )


def downgrade() -> None:
    op.drop_index("ix_song_covers_original", table_name="song_covers")
    op.drop_column("song_covers", "original_title_norm")
    op.drop_column("song_covers", "original_artist_key")
