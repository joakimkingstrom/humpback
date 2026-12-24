"""Talk at the edges of tracks (the analyser's talk_start_s, talk_end_s and talk_share), as the
player skips it: where a track's music starts after a spoken intro, and where talk at its end
begins. Settings → Play → Between tracks, "Skip talk at the start and end", turns it on; the
player leaves it in between tracks that follow each other on an album, where an intro is the
album's.

Only cuts of at least `LEAST_S` (a short spoken hook is the song's), none in a skit (talk over
`SKIT` of what was heard: there's nothing to trim), and never so much that under
`MUSIC_LEAST_S` of the track is left.
"""

from __future__ import annotations

from typing import Any

LEAST_S = 3.0
SKIT = 0.8
MUSIC_LEAST_S = 30.0


def _number(value: Any) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0.0


def music_between(measures: dict[str, Any], duration_s: float) -> tuple[float | None, float | None]:
    """(Where the music starts after talk at the start, where talk at the end begins), in
    seconds from the start; None for an edge with nothing to skip."""
    if _number(measures.get("talk_share")) > SKIT or duration_s <= 0:
        return None, None
    start, end = _number(measures.get("talk_start_s")), _number(measures.get("talk_end_s"))
    since = start if start >= LEAST_S else None
    until = duration_s - end if end >= LEAST_S else None
    if (until if until is not None else duration_s) - (since or 0.0) < MUSIC_LEAST_S:
        return None, None
    return since, until
