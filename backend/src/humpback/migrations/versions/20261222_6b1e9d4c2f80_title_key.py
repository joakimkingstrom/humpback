"""A library item's title folded to its letters and digits (`title_key`), what lists sort by
A to Z, as the letter index files it: "P.L.U.C.K." after "Place", "(What's the Story)" under W.

Revision ID: 6b1e9d4c2f80
Revises: f3c8a1e6d290
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "6b1e9d4c2f80"
down_revision = "f3c8a1e6d290"
branch_labels = None
depends_on = None

# humpback.db.fold.TITLE_KEY as it was when this was written (a later change to it comes
# with its own migration): lower case; accents taken off when there are letters beyond ASCII;
# then only letters and digits kept.
ACCENTED = (
    "àáâãäåçèéêëìíîïñòóôõöøùúûüýÿāăąćĉċčďđēĕėęěĝğġģĥħĩīĭįĵķĺļľŀłńņňōŏőŕŗřśŝşšţťŧũūŭůűųŵŷźżžǎǐǒǔșț"
)
PLAIN = (
    "aaaaaaceeeeiiiinoooooouuuuyyaaaccccddeeeeegggghhiiiijklllllnnnooorrrsssstttuuuuuuwyzzzaioust"
)
DOUBLE = {
    "ß": "ss",
    "æ": "ae",
    "Æ": "ae",
    "œ": "oe",
    "Œ": "oe",
    "ĳ": "ij",
    "Ĳ": "ij",
    "þ": "th",
    "Þ": "th",
    "ð": "d",
    "Ð": "d",
}
NAME = "coalesce(title_sort, title)"


def _title_key() -> str:
    plain = f"lower({NAME})"
    for letter, letters in DOUBLE.items():
        plain = f"replace({plain}, '{letter}', '{letters}')"
    plain = f"translate({plain}, '{ACCENTED + ACCENTED.upper()}', '{PLAIN + PLAIN}')"
    return (
        f"regexp_replace(CASE WHEN ({NAME} ~ '[^\\x01-\\x7f]') THEN {plain} "
        f"ELSE lower({NAME}) END, '[^a-z0-9]+', '', 'g')"
    )


TITLE_KEY = _title_key()
TABLES = ("artists", "albums", "tracks")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column("title_key", sa.Text(), sa.Computed(TITLE_KEY, persisted=True)),
        )


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "title_key")
