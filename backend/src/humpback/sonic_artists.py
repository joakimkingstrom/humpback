"""Which artists sound like which, from our own analysis: for a library of Humpback's own,
what Plex's sonic analysis gives a Plex server (humpback.sonic), kept in the same table
(`sonic_neighbours`) for the artist page's "Sounds like" and Play's Islands and Hubs.

An artist is the middle of their tracks' numbers (the analyser's one set a track,
`effnet_track`, each track counting the same). With enough artists, what they all have in
common is taken away first, so the ones that sound like everybody aren't everybody's
nearest. An artist's neighbours are the nearest of the others, the closest first.

Worked out again when the analysis has changed since (the worker's hourly look), at most
once a day.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_file
from humpback.db.models import (
    Library,
    SonicImport,
    SonicNeighbour,
    SonicScan,
    Track,
    TrackAnalysis,
)

KIND = "effnet_track"
NEIGHBOURS = 20
EVERY = dt.timedelta(days=1)
# Fewer artists than this have too little in common for it to be worth taking away.
CENTRE_FROM = 20
AT_ONCE = 1000


def nearest(
    data_dir: Path, tracks: dict[int, list[str]], most: int = NEIGHBOURS
) -> dict[int, list[int]]:
    """Each artist's nearest artists, the closest first, from their tracks' numbers
    (`tracks`: artist → the audio of their tracks). An artist with nothing analysed has
    none, and is nobody's."""
    wanted = sorted({audio_id for ids in tracks.values() for audio_id in ids})
    numbers = sonic_file.vectors(data_dir, KIND, wanted)
    keys: list[int] = []
    middles: list[Any] = []
    for key in sorted(tracks):
        mine = [numbers[audio_id] for audio_id in dict.fromkeys(tracks[key]) if audio_id in numbers]
        if mine:
            keys.append(key)
            middles.append(np.mean(np.stack(mine), axis=0))
    if len(keys) < 2:
        return {}
    matrix = np.stack(middles).astype(np.float32)
    if len(keys) >= CENTRE_FROM:
        matrix -= matrix.mean(axis=0)
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-9)
    most = min(most, len(keys) - 1)
    out: dict[int, list[int]] = {}
    for start in range(0, len(keys), AT_ONCE):
        scores = matrix[start : start + AT_ONCE] @ matrix.T
        for offset in range(len(scores)):
            row = scores[offset]
            row[start + offset] = -2.0  # (not itself)
            top = np.argpartition(-row, most - 1)[:most]
            top = top[np.argsort(-row[top])]
            # (Nothing that points the other way: with few artists, the nearest of what's
            # left can be nothing like it.)
            out[keys[start + offset]] = [keys[i] for i in top if row[i] > 0.0]
    return out


async def scan(db: AsyncSession, data_dir: Path, library_id: int) -> int:
    """Work out a server's artists' neighbours from our own analysis, and keep them. Returns
    how many links were found."""
    rows = await db.execute(
        select(Track.artist_rating_key, TrackAnalysis.audio_id)
        .join(
            TrackAnalysis,
            (TrackAnalysis.library_id == Track.library_id)
            & (TrackAnalysis.rating_key == Track.rating_key),
        )
        .where(Track.library_id == library_id, Track.artist_rating_key.is_not(None))
    )
    tracks: dict[int, list[str]] = {}
    for artist, audio_id in rows:
        if artist is not None:
            tracks.setdefault(artist, []).append(audio_id)
    found = await asyncio.to_thread(nearest, data_dir, tracks) if tracks else {}
    links = [
        {"library_id": library_id, "artist_rating_key": a, "neighbour_rating_key": b, "rank": rank}
        for a, near in found.items()
        for rank, b in enumerate(near)
    ]
    await db.execute(delete(SonicNeighbour).where(SonicNeighbour.library_id == library_id))
    for start in range(0, len(links), 5000):
        await db.execute(insert(SonicNeighbour).values(links[start : start + 5000]))
    now = dt.datetime.now(dt.UTC)
    await db.execute(
        insert(SonicScan)
        .values(library_id=library_id, scanned_at=now, artists=len(found), links=len(links))
        .on_conflict_do_update(
            index_elements=[SonicScan.library_id],
            set_={"scanned_at": now, "artists": len(found), "links": len(links)},
        )
    )
    await db.commit()
    return len(links)


async def scan_due(
    db: AsyncSession, data_dir: Path, now: dt.datetime | None = None
) -> dict[int, int]:
    """`scan` for each library of our own whose analysis was read since its neighbours were
    last worked out, a day ago or more (or never). Returns the links found, by server."""
    now = now or dt.datetime.now(dt.UTC)
    rows = await db.execute(
        select(SonicImport.library_id, SonicImport.imported_at, SonicScan.scanned_at)
        .join(Library, Library.id == SonicImport.library_id)
        .outerjoin(SonicScan, SonicScan.library_id == SonicImport.library_id)
        .where(Library.kind == "own")
    )
    out: dict[int, int] = {}
    for library_id, imported_at, scanned_at in rows.all():
        if scanned_at is None or (imported_at > scanned_at and now - scanned_at >= EVERY):
            out[library_id] = await scan(db, data_dir, library_id)
    return out
