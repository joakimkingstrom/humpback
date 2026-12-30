"""Whether a song credits an artist who isn't its album's artist: "Appears on" on artist pages.

A song credits them when its track artist is them ("Various Artists"
compilations), when they're one of the names in it ("Jay-Z feat. Rihanna", "Simon & Garfunkel"),
or when its title names them as a guest ("Umbrella (feat. Jay-Z)"). Names are compared whole
after normalising, so "Kiss" doesn't match "Kissing the Pink". A name that is itself an artist
in the library isn't split: "Simon & Garfunkel" isn't "Simon" and "Garfunkel".
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from humpback.sync.parse import normalise_artist

# Between names in a credit. Always a guest or another act: "A feat. B", "A with B", "A vs. B".
_GUEST = re.compile(
    r"\s*(?:\bfeat\b\.?|\bft\b\.?|\bfeaturing\b|\bwith\b|\bvs\b\.?)\s*", re.IGNORECASE
)
# Between names, unless they're one band's name: "A, B & C", "A x B" (but "Simon & Garfunkel",
# "Earth, Wind & Fire").
_TOGETHER = re.compile(r"\s*(?:,|;|&|\+|/|\bx\b|\band\b)\s*", re.IGNORECASE)
# A guest in a song's title: "Song (feat. A & B)", "Song [ft. A]", "Song feat. A".
_TITLE_GUESTS = (
    re.compile(r"[(\[]\s*(?:feat\b\.?|ft\b\.?|featuring|with)\s+([^)\]]+)[)\]]", re.IGNORECASE),
    re.compile(r"\s(?:feat\b\.?|ft\b\.?|featuring)\s+(.+)$", re.IGNORECASE),
)


def names(credit: str, known: frozenset[str] = frozenset()) -> set[str]:
    """The normalised names in a credit: the whole of it, and each name in it. A part that is
    one of the `known` artists (normalised) stays whole."""
    found = {normalise_artist(credit)}
    for part in _GUEST.split(credit):
        if not part.strip():
            continue
        whole = normalise_artist(part)
        found.add(whole)
        if whole not in known:
            found.update(normalise_artist(p) for p in _TOGETHER.split(part) if p.strip())
    found.discard("")
    return found


def guests(title: str, known: frozenset[str] = frozenset()) -> set[str]:
    """The normalised names a song's title credits as guests."""
    found: set[str] = set()
    for pattern in _TITLE_GUESTS:
        for match in pattern.finditer(title):
            found |= names(match.group(1), known)
    return found


def credits(
    key: str,
    track_artist_key: str | None,
    track_artist: str | None,
    title: str,
    known: frozenset[str] = frozenset(),
) -> bool:
    """Whether the song credits the artist whose normalised name is `key`. `known`: the
    library's artists (normalised), whose names aren't split."""
    if track_artist_key == key:
        return True
    if track_artist and key in names(track_artist, known):
        return True
    return key in guests(title, known)


def leads(
    key: str, track_artist_key: str | None, credit: str | None, known: frozenset[str] = frozenset()
) -> bool:
    """Whether a song's credit is the artist's own or starts with them ("Them", "Them & A",
    "Them feat. A"): not a guest on somebody else's song."""
    if track_artist_key == key:
        return True
    if not credit:
        return False
    first = next((p for p in _GUEST.split(credit) if p.strip()), "")
    whole = normalise_artist(first)
    if whole == key or whole in known:
        return whole == key
    return normalise_artist(next((p for p in _TOGETHER.split(first) if p.strip()), "")) == key


# --- a credit's names, each to link to its artist -------------------------------------------

# What can stand between two names, a guest's bracket too ("A (feat. B)").
_BETWEEN = re.compile(rf"\s*[(\[]?{_GUEST.pattern}|{_TOGETHER.pattern}", re.IGNORECASE)
_LONGEST = 8  # pieces in one name ("Emerson, Lake & Palmer" has three)
_PIECES = 40  # in a credit; whatever comes after stays plain


def _pieces(credit: str) -> list[tuple[int, int]]:
    """Where the pieces between what can stand between names start and end."""
    found: list[tuple[int, int]] = []
    start = 0
    for match in _BETWEEN.finditer(credit):
        found.append((start, match.start()))
        start = match.end()
    found.append((start, len(credit)))
    return found[:_PIECES]


def _name(credit: str, start: int, end: int) -> tuple[int, int]:
    """The name in this stretch, without the spaces round it and a bracket only closed there."""
    while start < end and credit[start].isspace():
        start += 1
    while start < end and (
        credit[end - 1].isspace()
        or (credit[end - 1] == ")" and "(" not in credit[start:end])
        or (credit[end - 1] == "]" and "[" not in credit[start:end])
    ):
        end -= 1
    return start, end


def undotted(name: str) -> str:
    """A normalised name without its full stops: "Dr Dre" is "Dr. Dre"."""
    return name.replace(".", "").strip()


def possible(credit: str) -> set[str]:
    """Every name (normalised) that could be in a credit, to look up: "Earth, Wind & Fire
    feat. B" has "Earth", "Wind", "Earth, Wind & Fire", "B" and more."""
    pieces = _pieces(credit)
    found: set[str] = set()
    for i, (first, _) in enumerate(pieces):
        for _, last in pieces[i : i + _LONGEST]:
            start, end = _name(credit, first, last)
            if start < end:
                found.add(normalise_artist(credit[start:end]))
    found.discard("")
    return found


def split(credit: str, artists: Mapping[str, int]) -> list[tuple[str, int | None]]:
    """A credit in pieces, each artist's name with their key (`artists`: by normalised name,
    with or without its full stops) and what's between with none. Joined, they're the credit
    as it was. The longest name that's an artist wins, so "Earth, Wind & Fire" is one link when
    they're in the library."""
    pieces = _pieces(credit)
    out: list[tuple[str, int | None]] = []
    done = i = 0
    while i < len(pieces):
        for j in range(min(i + _LONGEST, len(pieces)) - 1, i - 1, -1):
            start, end = _name(credit, pieces[i][0], pieces[j][1])
            name = normalise_artist(credit[start:end]) if start < end else ""
            key = artists.get(name, artists.get(undotted(name))) if name else None
            if key is not None:
                if start > done:
                    out.append((credit[done:start], None))
                out.append((credit[start:end], key))
                done, i = end, j
                break
        i += 1
    if done < len(credit):
        out.append((credit[done:], None))
    return out
