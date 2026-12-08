"""Our sonic analysis measured against Plex's: for tracks whose nearest tracks were taken from
Plex (plekstender.sonic_tracks), how many of Plex's few nearest are also ours, overall and for
each genre; and the same between every two of them, Plex's and each of our sets of numbers.
The first of the three measurements that decide whether ours is good enough.

Only tracks all of them know are compared: Plex's list is cut down to analysed tracks, and
ours are searched among the server's analysed tracks. Each names the same number of tracks:
a track of which Plex knows fewer analysed ones than that is left out. On a big library a
sample of the tracks is used."""

from __future__ import annotations

import asyncio
import random
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from plekstender import sonic_file
from plekstender.db.models import (
    ItemTag,
    PlexSonicTrack,
    PlexTrackNeighbour,
    Tag,
    Track,
    TrackAnalysis,
)


@dataclass
class Comparison:
    tracks: int = 0
    # Of Plex's nearest, the share that's among ours too (0-1), averaged over the tracks.
    overlap: float = 0.0
    # How much of each one's nearest is by the track's own artist.
    plex_same_artist: float = 0.0
    ours_same_artist: float = 0.0
    # (genre, tracks, overlap), the genres with the most tracks first.
    genres: list[tuple[str, int, float]] = field(default_factory=list)
    # (one, the other, the share of their nearest they have in common): "plex" and each of
    # our sets of numbers, every two of them.
    pairs: list[tuple[str, str, float]] = field(default_factory=list)


def _ours(
    data_dir: Path, kind: str, among: list[str], asked: list[str], depth: int
) -> dict[str, list[str]]:
    """For each asked track, its `depth` nearest among these tracks (audio ids)."""
    current = sonic_file._current(data_dir)
    if not current or kind not in current.get("kinds", {}):
        return {}
    try:
        _ids, index, matrix = sonic_file._load(
            str(sonic_file._folder(data_dir)), current["name"], kind
        )
    except OSError, ValueError:
        return {}
    among = [a for a in among if a in index]
    place = {a: i for i, a in enumerate(among)}
    rows = np.fromiter((index[a] for a in among), dtype=np.int64, count=len(among))
    order = np.argsort(rows)  # (read from the file in its own order)
    some = np.empty((len(among), matrix.shape[1]), dtype=np.float32)
    for start in range(0, len(among), 20_000):
        part = order[start : start + 20_000]
        some[part] = matrix[rows[part]]
    some /= np.maximum(np.linalg.norm(some, axis=1, keepdims=True), 1e-9)
    out: dict[str, list[str]] = {}
    asked = [a for a in asked if a in place]
    depth = min(depth, len(among) - 1)
    if depth <= 0:
        return {}
    for start in range(0, len(asked), 100):
        batch = asked[start : start + 100]
        own = np.fromiter((place[a] for a in batch), dtype=np.int64, count=len(batch))
        scores = some[own] @ some.T
        scores[np.arange(len(batch)), own] = -2
        top = np.argpartition(-scores, depth - 1, axis=1)[:, :depth]
        for i, audio_id in enumerate(batch):
            best = top[i][np.argsort(-scores[i, top[i]])]
            out[audio_id] = [among[j] for j in best]
    return out


async def compare(
    db: AsyncSession,
    data_dir: Path,
    server_id: int,
    kind: str,
    *,
    depth: int = 5,
    sample: int = 500,
    genre_least: int = 20,
) -> Comparison:
    analysed: dict[int, str] = dict(
        (
            await db.execute(
                select(TrackAnalysis.rating_key, TrackAnalysis.audio_id).where(
                    TrackAnalysis.server_id == server_id
                )
            )
        ).all()
    )
    artists: dict[int, int | None] = dict(
        (
            await db.execute(
                select(Track.rating_key, Track.artist_rating_key).where(
                    Track.server_id == server_id, Track.rating_key.in_(analysed)
                )
            )
        ).all()
    )
    asked_rows = (
        await db.execute(
            select(PlexSonicTrack.id, PlexSonicTrack.rating_key).where(
                PlexSonicTrack.server_id == server_id, PlexSonicTrack.asked_at.is_not(None)
            )
        )
    ).all()
    asked = sorted((row_id, key) for row_id, key in asked_rows if key in analysed)
    if len(asked) > sample:
        asked = random.Random(0).sample(asked, sample)  # noqa: S311 (the same sample each time)
    if not asked:
        return Comparison()

    other = aliased(PlexSonicTrack)
    plex: dict[int, list[int]] = defaultdict(list)
    for key, near in await db.execute(
        select(PlexSonicTrack.rating_key, other.rating_key)
        .join(PlexTrackNeighbour, PlexTrackNeighbour.track_id == PlexSonicTrack.id)
        .join(other, other.id == PlexTrackNeighbour.neighbour_id)
        .where(PlexSonicTrack.id.in_([row_id for row_id, _ in asked]))
        .order_by(PlexSonicTrack.id, PlexTrackNeighbour.position)
    ):
        # (Only tracks ours could name too, and not another copy of the same audio.)
        if near in analysed and analysed[near] != analysed[key] and len(plex[key]) < depth:
            plex[key].append(near)

    key_of: dict[str, int] = {}
    for key, audio_id in sorted(analysed.items(), reverse=True):
        key_of[audio_id] = key  # (the lowest key of each audio)
    asked_audio = [analysed[key] for _, key in asked]
    by_kind: dict[str, dict[str, list[str]]] = {}
    for one in dict.fromkeys((kind, *sonic_file.KINDS)):
        found = await asyncio.to_thread(_ours, data_dir, one, sorted(key_of), asked_audio, depth)
        if found:
            by_kind[one] = found
    ours_by_audio = by_kind.get(kind, {})

    genres: dict[int, list[str]] = defaultdict(list)
    wanted_artists = {artists.get(key) for _, key in asked} - {None}
    for artist, name in await db.execute(
        select(ItemTag.rating_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(
            ItemTag.server_id == server_id,
            Tag.kind == "genre",
            ItemTag.rating_key.in_(wanted_artists),
        )
    ):
        genres[artist].append(name)

    overlaps: list[float] = []
    same_plex: list[float] = []
    same_ours: list[float] = []
    by_genre: dict[str, list[float]] = defaultdict(list)
    shared: dict[tuple[str, str], list[float]] = defaultdict(list)
    for _, key in asked:
        theirs = plex.get(key)
        ours = ours_by_audio.get(analysed[key])
        # (Each names as many as the other: fewer than that from Plex, and it's left out.)
        if not theirs or not ours or len(theirs) != len(ours):
            continue
        ours_audio = set(ours)
        overlap = sum(analysed[k] in ours_audio for k in theirs) / len(theirs)
        overlaps.append(overlap)
        named = {"plex": {analysed[k] for k in theirs}}
        for one, lists in by_kind.items():
            if len(lists.get(analysed[key], [])) == len(theirs):
                named[one] = set(lists[analysed[key]])
        for a, b in combinations(named, 2):
            shared[a, b].append(len(named[a] & named[b]) / len(theirs))
        by = artists.get(key)
        same_plex.append(sum(artists.get(k) == by for k in theirs) / len(theirs))
        same_ours.append(sum(artists.get(key_of[a]) == by for a in ours) / len(theirs))
        for genre in genres.get(by or -1, []):
            by_genre[genre].append(overlap)
    if not overlaps:
        return Comparison()

    def mean(values: list[float]) -> float:
        return round(sum(values) / len(values), 4)

    return Comparison(
        tracks=len(overlaps),
        overlap=mean(overlaps),
        plex_same_artist=mean(same_plex),
        ours_same_artist=mean(same_ours),
        genres=sorted(
            (
                (genre, len(values), mean(values))
                for genre, values in by_genre.items()
                if len(values) >= genre_least
            ),
            key=lambda item: (-item[1], item[0]),
        ),
        pairs=[(a, b, mean(values)) for (a, b), values in shared.items()],
    )
