"""A sound of your own: the tracks that sound like a handful of artists you choose, for the
playlist builder (and so the stations that play from a playlist).

The chosen artists' analysed tracks mark out a region of the sound (humpback-sonic's numbers);
a track is in when it sits about as close to them as to its own nearest tracks, and "how far
astray" loosens that. Artists you don't want push the edge away: a track nearer to theirs
than to the chosen ones is out. It's a rule, not a list, so it's worked out again whenever
the playlist is, and new albums that fall inside join by themselves.
"""

from __future__ import annotations

import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_file, sonic_pool
from humpback.db.models import Track, TrackAnalysis

KIND = "effnet_track"
# How long the comparison may take (s): longer than a lookup, as it reads every track.
REGION_TIMEOUT_S = 60.0
# How close a track must sit to the chosen artists' tracks, for each step astray (see
# sonic_file.near_these: 1 is right among them). Picked on a real library: with four artists
# of about 450 tracks between them among 11,000, the steps let in from about a hundred
# others to about two thousand.
AT_LEAST = (0.97, 0.94, 0.9, 0.86, 0.8)
KEPT_S = 600.0

_kept: dict[tuple[object, ...], tuple[float, list[int]]] = {}


async def _audio(db: AsyncSession, library_id: int, artists: list[int]) -> list[str]:
    if not artists:
        return []
    rows = await db.scalars(
        select(TrackAnalysis.audio_id)
        .join(
            Track,
            (Track.library_id == TrackAnalysis.library_id)
            & (Track.item_key == TrackAnalysis.item_key),
        )
        .where(TrackAnalysis.library_id == library_id, Track.artist_item_key.in_(artists))
        .distinct()
    )
    return list(rows)


async def tracks(
    db: AsyncSession,
    data_dir: Path,
    library_id: int,
    artists: list[int],
    not_artists: list[int],
    astray: int,
) -> list[int]:
    """The server's tracks, other than the artists' own, that sound like these artists'
    (kept a few minutes: the builder asks again at every change)."""
    key = (library_id, tuple(sorted(artists)), tuple(sorted(not_artists)), astray)
    hit = _kept.get(key)
    if hit and time.monotonic() - hit[0] < KEPT_S:
        return hit[1]
    these = await _audio(db, library_id, artists)
    out: list[int] = []
    if these:
        # (In a process of its own, see humpback.sonic_pool: it compares every track with
        # the artists', a few seconds on a big library. Too slow, and none this time, and
        # not kept: asked again next time.)
        try:
            found = await sonic_pool.run(
                sonic_file.near_these,
                data_dir,
                KIND,
                these,
                await _audio(db, library_id, not_artists),
                AT_LEAST[astray],
                limit_s=REGION_TIMEOUT_S,
            )
        except sonic_pool.Unanswered:
            return []
        for start in range(0, len(found), 20_000):
            out.extend(
                await db.scalars(
                    select(TrackAnalysis.item_key).where(
                        TrackAnalysis.library_id == library_id,
                        TrackAnalysis.audio_id.in_(found[start : start + 20_000]),
                    )
                )
            )
    _kept[key] = (time.monotonic(), out)
    if len(_kept) > 64:  # (an old one goes)
        _kept.pop(next(iter(_kept)))
    return out
