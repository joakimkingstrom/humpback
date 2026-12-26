"""Which artists sound like which, from our own analysis: for a library of Humpback's own,
what Plex's sonic analysis gives a Plex server (humpback.sonic), kept in the same table
(`sonic_neighbours`) for the artist page's "Sounds like" and Play's Islands and Hubs. The
soniverse's places are worked out at the same time (humpback.soniverse).

An artist is the middle of their tracks' numbers (the analyser's one set a track,
`effnet_track`, each track counting the same). With enough artists, what they all have in
common is taken away first, so the ones that sound like everybody aren't everybody's
nearest. An artist's neighbours are the nearest of the others, the closest first.

Worked out again when the analysis or the genre and style tags have changed since (the
worker's hourly look), at most once a day.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import genres, my_library, sonic_file, soniverse
from humpback.db.models import (
    Album,
    Artist,
    ItemTag,
    Library,
    SonicImport,
    SonicNeighbour,
    SonicScan,
    SoniversePoint,
    Tag,
    Track,
    TrackAnalysis,
)

KIND = "effnet_track"
NEIGHBOURS = 20
EVERY = dt.timedelta(days=1)
# Fewer artists than this have too little in common for it to be worth taking away.
CENTRE_FROM = 20
AT_ONCE = 1000


def fingerprints(data_dir: Path, tracks: dict[int, list[str]]) -> tuple[list[int], Any]:
    """The artists with something analysed (in key order) and their numbers, one row each:
    the middle of their tracks' numbers, what they all have in common taken away (with
    enough of them), each row one long (`tracks`: artist → the audio of their tracks)."""
    wanted = sorted({audio_id for ids in tracks.values() for audio_id in ids})
    numbers = sonic_file.vectors(data_dir, KIND, wanted)
    keys: list[int] = []
    middles: list[Any] = []
    for key in sorted(tracks):
        mine = [numbers[audio_id] for audio_id in dict.fromkeys(tracks[key]) if audio_id in numbers]
        if mine:
            keys.append(key)
            middles.append(np.mean(np.stack(mine), axis=0))
    if not keys:
        return [], np.zeros((0, 0), dtype=np.float32)
    matrix = np.stack(middles).astype(np.float32)
    if len(keys) >= CENTRE_FROM:
        matrix -= matrix.mean(axis=0)
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-9)
    return keys, matrix


def nearest(
    data_dir: Path, tracks: dict[int, list[str]], most: int = NEIGHBOURS
) -> dict[int, list[int]]:
    """Each artist's nearest artists, the closest first, from their tracks' numbers
    (`tracks`: artist → the audio of their tracks). An artist with nothing analysed has
    none, and is nobody's."""
    keys, matrix = fingerprints(data_dir, tracks)
    return nearest_of(keys, matrix, most)


def nearest_of(keys: list[int], matrix: Any, most: int = NEIGHBOURS) -> dict[int, list[int]]:
    """`nearest`, from the artists' `fingerprints`."""
    if len(keys) < 2:
        return {}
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


async def _tagged(db: AsyncSession, library_id: int) -> dict[int, list[set[str]]]:
    """The genre and style tags of each artist's albums, and their own as one more."""
    kinds = Tag.kind.in_(("genre", "style"))
    own = await db.execute(
        select(Artist.item_key, Artist.item_key, Tag.name)
        .join(
            ItemTag,
            (ItemTag.library_id == Artist.library_id) & (ItemTag.item_key == Artist.item_key),
        )
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(Artist.library_id == library_id, kinds)
    )
    albums = await db.execute(
        select(Album.artist_item_key, Album.item_key, Tag.name)
        .join(
            ItemTag,
            (ItemTag.library_id == Album.library_id) & (ItemTag.item_key == Album.item_key),
        )
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(Album.library_id == library_id, Album.artist_item_key.is_not(None), kinds)
    )
    out: dict[int, dict[int, set[str]]] = {}
    for artist, item, name in [*own, *albums]:
        out.setdefault(artist, {}).setdefault(item, set()).add(name)
    return {artist: list(items.values()) for artist, items in out.items()}


def _hash(tagged: dict[int, list[set[str]]]) -> str:
    """The same for the same tags, whatever order they were read in."""
    said = sorted(
        (artist, sorted(sorted(item) for item in items)) for artist, items in tagged.items()
    )
    return hashlib.sha256(repr(said).encode()).hexdigest()


async def scan(db: AsyncSession, data_dir: Path, library_id: int) -> int:
    """Work out a server's artists' neighbours from our own analysis, and their places on
    the soniverse, and keep them. Returns how many links were found."""
    rows = await db.execute(
        select(Track.artist_item_key, TrackAnalysis.audio_id, TrackAnalysis.styles)
        .join(
            TrackAnalysis,
            (TrackAnalysis.library_id == Track.library_id)
            & (TrackAnalysis.item_key == Track.item_key),
        )
        .where(Track.library_id == library_id, Track.artist_item_key.is_not(None))
    )
    tracks: dict[int, list[str]] = {}
    styles: dict[int, list[Any]] = {}
    for artist, audio_id, heard in rows:
        if artist is not None:
            tracks.setdefault(artist, []).append(audio_id)
            styles.setdefault(artist, []).extend(heard or [])
    tagged = await _tagged(db, library_id)
    was = await db.execute(select(SoniversePoint).where(SoniversePoint.library_id == library_id))
    before = {
        p.artist_item_key: soniverse.Point(
            p.x, p.y, p.z, p.u, p.v, p.crowd3, p.crowd2, p.genre, p.style, p.genres
        )
        for p in was.scalars()
    }

    def work_out() -> tuple[dict[int, list[int]], dict[int, soniverse.Point]]:
        keys, matrix = fingerprints(data_dir, tracks)
        kinds = {k: genres.genres_of(tagged.get(k, []), styles.get(k, [])) for k in keys}
        return nearest_of(keys, matrix), soniverse.place(keys, matrix, kinds, before)

    found, places = await asyncio.to_thread(work_out) if tracks else ({}, {})
    links = [
        {"library_id": library_id, "artist_item_key": a, "neighbour_item_key": b, "rank": rank}
        for a, near in found.items()
        for rank, b in enumerate(near)
    ]
    await db.execute(delete(SonicNeighbour).where(SonicNeighbour.library_id == library_id))
    for start in range(0, len(links), 5000):
        await db.execute(insert(SonicNeighbour).values(links[start : start + 5000]))
    points = [
        {"library_id": library_id, "artist_item_key": key, **vars(point)}
        for key, point in places.items()
    ]
    await db.execute(delete(SoniversePoint).where(SoniversePoint.library_id == library_id))
    for start in range(0, len(points), 2000):
        await db.execute(insert(SoniversePoint).values(points[start : start + 2000]))
    done = {
        "scanned_at": dt.datetime.now(dt.UTC),
        "artists": len(found),
        "links": len(links),
        "tags": _hash(tagged),
    }
    await db.execute(
        insert(SonicScan)
        .values(library_id=library_id, **done)
        .on_conflict_do_update(index_elements=[SonicScan.library_id], set_=done)
    )
    # (What's near what's in someone's own part of the library may have changed.)
    await my_library.refresh_all(db, library_id)
    await db.commit()
    return len(links)


async def scan_due(
    db: AsyncSession, data_dir: Path, now: dt.datetime | None = None
) -> dict[int, int]:
    """`scan` for each library of our own whose analysis was read, or whose genre and style
    tags changed, since its neighbours were last worked out, a day ago or more (or never); or that
    has no soniverse yet, at the next look (not a day later), when it has artists to place.
    Returns the links found, by server."""
    now = now or dt.datetime.now(dt.UTC)
    placed = select(SoniversePoint.library_id).where(
        SoniversePoint.library_id == SonicImport.library_id,
        # (Placed before My library's genres were worked out: once more.)
        SoniversePoint.genres.is_not(None),
    )
    rows = await db.execute(
        select(
            SonicImport.library_id,
            SonicImport.imported_at,
            SonicScan.scanned_at,
            SonicScan.artists,
            SonicScan.tags,
            placed.exists().label("placed"),
        )
        .join(Library, Library.id == SonicImport.library_id)
        .outerjoin(SonicScan, SonicScan.library_id == SonicImport.library_id)
        .where(Library.kind == "own")
    )
    out: dict[int, int] = {}
    for library_id, imported_at, scanned_at, artists, tags, has_map in rows.all():
        if (
            scanned_at is None
            # (Artists found last time but no map: made before the soniverse came along.)
            or (not has_map and artists > 0)
            or (
                now - scanned_at >= EVERY
                and (imported_at > scanned_at or tags != _hash(await _tagged(db, library_id)))
            )
        ):
            out[library_id] = await scan(db, data_dir, library_id)
    return out
