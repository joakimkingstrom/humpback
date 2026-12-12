"""Albums whose files don't sound as good as their format says, by our own analysis.

Two lists, both from what humpback-sonic measured of each track (how high its frequencies
reach, and how much of it is clipped):

- lossless albums that may have been made from lossy files. A lossy encoder cuts everything
  above a set frequency, the same for every track; a real recording tails off wherever the
  music does, a little differently each track. So: every measured track lossless, none
  reaching past where lossy files stop, and all of them stopping at about the same height.
  (An old or dark recording reaches low too, but its tracks differ by far more.)
- albums mastered so loud that the peaks are cut off. Nothing's wrong with those files:
  another edition may sound better.

Reading only: nothing is changed.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Album, Artist, Track, TrackAnalysis
from humpback.tags.duplicates import CLIPPED, LOSSLESS, LOSSY_BELOW_HZ

# An album is judged by at least this many measured tracks (one or two can agree by chance).
TRACKS_LEAST = 3
# "About the same height": the highest and the lowest reaching track this close together.
# (Albums made from lossy files measure 50-250 Hz apart; real ones that reach low, 1 kHz+.)
SAME_HEIGHT_HZ = 300.0
# Clipped albums: this share of their tracks clipped (CLIPPED), and the most listed.
CLIPPED_TRACKS = 0.5
MOST = 200


@dataclass(frozen=True)
class AlbumSound:
    rating_key: int
    title: str
    artist: str | None
    year: int | None
    tracks: int  # (measured)
    cutoff_hz: int  # the highest any of its tracks reaches
    clipped_share: float  # of the samples, on average


@dataclass(frozen=True)
class SoundQuality:
    tracks: int  # measured, of the whole library
    lossy: list[AlbumSound]  # the lowest reaching first
    clipped: list[AlbumSound]  # the most clipped first


async def sound_quality(db: AsyncSession, library_id: int) -> SoundQuality:
    rows = await db.execute(
        select(
            Track.album_rating_key,
            Track.file_format,
            TrackAnalysis.measures["cutoff_hz"].as_float(),
            TrackAnalysis.measures["clipped_share"].as_float(),
        )
        .join(
            TrackAnalysis,
            (TrackAnalysis.library_id == Track.library_id)
            & (TrackAnalysis.rating_key == Track.rating_key),
        )
        .where(Track.library_id == library_id, Track.album_rating_key.is_not(None))
    )
    by_album: dict[int, list[tuple[str, float, float]]] = defaultdict(list)
    measured = 0
    for album, fmt, cutoff, clipped in rows:
        if cutoff is None or clipped is None:
            continue  # (analysed before these were measured)
        measured += 1
        by_album[album].append(((fmt or "").lower(), cutoff, clipped))

    lossy: dict[int, tuple[int, int, float]] = {}
    loud: dict[int, tuple[int, int, float]] = {}
    for album, tracks in by_album.items():
        if len(tracks) < TRACKS_LEAST:
            continue
        reach = [cutoff for _, cutoff, _ in tracks]
        mean = sum(share for _, _, share in tracks) / len(tracks)
        found = (len(tracks), round(max(reach)), mean)
        if (
            all(fmt in LOSSLESS for fmt, _, _ in tracks)
            and max(reach) < LOSSY_BELOW_HZ
            and max(reach) - min(reach) <= SAME_HEIGHT_HZ
        ):
            lossy[album] = found
        if sum(share >= CLIPPED for _, _, share in tracks) >= CLIPPED_TRACKS * len(tracks):
            loud[album] = found

    lowest = sorted(lossy, key=lambda a: lossy[a][1])[:MOST]
    loudest = sorted(loud, key=lambda a: -loud[a][2])[:MOST]
    named = await _named(db, library_id, {*lowest, *loudest})

    def out(album: int, found: tuple[int, int, float]) -> AlbumSound:
        title, artist, year = named.get(album, ("", None, None))
        return AlbumSound(album, title, artist, year, *found)

    return SoundQuality(
        tracks=measured,
        lossy=[out(a, lossy[a]) for a in lowest],
        clipped=[out(a, loud[a]) for a in loudest],
    )


async def _named(
    db: AsyncSession, library_id: int, albums: set[int]
) -> dict[int, tuple[str, str | None, int | None]]:
    if not albums:
        return {}
    rows = await db.execute(
        select(Album.rating_key, Album.title, Artist.title, Album.year)
        .outerjoin(
            Artist,
            (Artist.library_id == Album.library_id)
            & (Artist.rating_key == Album.artist_rating_key),
        )
        .where(Album.library_id == library_id, Album.rating_key.in_(albums))
    )
    return {key: (title, artist, year) for key, title, artist, year in rows}
