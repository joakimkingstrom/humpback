"""Whether a song credits an artist who isn't its album's artist: "Appears on" on artist pages.

A song credits them when its track artist (Plex's `originalTitle`) is them ("Various Artists"
compilations), when they're one of the names in it ("Jay-Z feat. Rihanna", "Simon & Garfunkel"),
or when its title names them as a guest ("Umbrella (feat. Jay-Z)"). Names are compared whole
after normalising, so "Kiss" doesn't match "Kissing the Pink".
"""

from __future__ import annotations

import re

from plekstender.sync.parse import normalise_artist

# Between names in a credit: "A, B & C", "A feat. B", "A x B", "A with B", "A vs. B".
_SEPARATORS = re.compile(
    r"\s*(?:,|;|&|\+|/|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b|\bwith\b|\bx\b|\band\b|\bvs\b\.?)\s*",
    re.IGNORECASE,
)
# A guest in a song's title: "Song (feat. A & B)", "Song [ft. A]", "Song feat. A".
_TITLE_GUESTS = (
    re.compile(r"[(\[]\s*(?:feat\b\.?|ft\b\.?|featuring|with)\s+([^)\]]+)[)\]]", re.IGNORECASE),
    re.compile(r"\s(?:feat\b\.?|ft\b\.?|featuring)\s+(.+)$", re.IGNORECASE),
)


def names(credit: str) -> set[str]:
    """The normalised names in a credit: the whole of it, and each name between separators."""
    found = {normalise_artist(credit)}
    found.update(normalise_artist(part) for part in _SEPARATORS.split(credit) if part.strip())
    found.discard("")
    return found


def guests(title: str) -> set[str]:
    """The normalised names a song's title credits as guests."""
    found: set[str] = set()
    for pattern in _TITLE_GUESTS:
        for match in pattern.finditer(title):
            found |= names(match.group(1))
    return found


def credits(key: str, track_artist_key: str | None, track_artist: str | None, title: str) -> bool:
    """Whether the song credits the artist whose normalised name is `key`."""
    if track_artist_key == key:
        return True
    if track_artist and key in names(track_artist):
        return True
    return key in guests(title)
