"""Whether a song credits an artist who isn't its album's artist: "Appears on" on artist pages.

A song credits them when its track artist (Plex's `originalTitle`) is them ("Various Artists"
compilations), when they're one of the names in it ("Jay-Z feat. Rihanna", "Simon & Garfunkel"),
or when its title names them as a guest ("Umbrella (feat. Jay-Z)"). Names are compared whole
after normalising, so "Kiss" doesn't match "Kissing the Pink". A name that is itself an artist
in the library isn't split: "Simon & Garfunkel" isn't "Simon" and "Garfunkel".
"""

from __future__ import annotations

import re

from plekstender.sync.parse import normalise_artist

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
