"""Names put in order the way the A to Z index files them: by their letters and digits
only, lower case and without accents, so "P.L.U.C.K." comes after "Place" and "(What's the
Story)" is under W. In SQL (`sort_key`, kept in a column as `TITLE_KEY`) and in Python
(`folded`), the same."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import case, func, literal_column
from sqlalchemy.dialects import postgresql

# Letters with accents (and the like) and the plain letter each is filed under, so a name is
# sorted where the A to Z index files it. (Listed here, not left to the database's locale,
# so the order is the same whichever collation it has.)
_ACCENTED = (
    "àáâãäåçèéêëìíîïñòóôõöøùúûüýÿāăąćĉċčďđēĕėęěĝğġģĥħĩīĭįĵķĺļľŀłńņňōŏőŕŗřśŝşšţťŧũūŭůűųŵŷźżžǎǐǒǔșț"
)
_PLAIN = (
    "aaaaaaceeeeiiiinoooooouuuuyyaaaccccddeeeeegggghhiiiijklllllnnnooorrrsssstttuuuuuuwyzzzaioust"
)
# Those that stand for two letters.
_DOUBLE = {"ß": "ss", "æ": "ae", "œ": "oe", "ĳ": "ij", "þ": "th", "ð": "d"}
_FOLD_TABLE = str.maketrans(_ACCENTED, _PLAIN)
_NOT_FILED = re.compile(r"[^a-z0-9]+")


def sort_key(name: Any) -> Any:
    """What a name is put in order by, A to Z: lower case, accents taken off, and only its
    letters and digits, so "P.L.U.C.K." comes after "Place" and "(What's the Story)" is under
    W, where the letter index files them. `folded` does the same in Python."""
    lowered = func.lower(name)
    # Accents are taken off only in names that have letters beyond ASCII: most don't, and
    # it's by far the slowest part. (Capitals too: lower() leaves them be in a database with
    # the C locale.)
    plain = lowered
    for letter, letters in _DOUBLE.items():
        for one in (letter, letter.upper()):
            if len(one) == 1:
                plain = func.replace(plain, one, letters)
    plain = func.translate(plain, _ACCENTED + _ACCENTED.upper(), _PLAIN + _PLAIN)
    beyond_ascii = name.op("~", is_comparison=True)(r"[^\x01-\x7f]")
    return func.regexp_replace(case((beyond_ascii, plain), else_=lowered), "[^a-z0-9]+", "", "g")


def folded(name: object) -> str:
    """`sort_key` of a name already fetched ("Lá Roux" -> "laroux")."""
    lowered = str(name or "").lower()
    for letter, letters in _DOUBLE.items():
        lowered = lowered.replace(letter, letters)
    return _NOT_FILED.sub("", lowered.translate(_FOLD_TABLE))


def _sql(expression: Any) -> str:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
    return str(expression.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))


# An item's title folded (its sort title, else its title), as Postgres keeps it in the
# `title_key` column, worked out whenever the row is written.
TITLE_KEY = _sql(sort_key(literal_column("coalesce(title_sort, title)")))
