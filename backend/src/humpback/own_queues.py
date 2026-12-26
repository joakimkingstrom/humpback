"""Play queues of a library of Humpback's own.

The player's routes ask "the server" for a queue and get back what Plex would send (a
container of tracks, each with its item id in the queue), so for a library of our own
(humpback.library_client) these make the same answers from the database: the queue's order is
one row (`own_queues`), and each track is described from what the scan and the sonic analysis
know of it.

A track's level (for loudness levelling) is from humpback-sonic's measurement of its loudness: the
gain to ReplayGain's reference, -18 LUFS. An album's is its tracks' loudness together, by
their lengths. Peaks aren't measured, so nothing here says how far a track can be turned up
before it clips: the player's limiter catches that.
"""

from __future__ import annotations

import datetime as dt
import math
import random
import re
from typing import Any

from sqlalchemy import and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_playlists
from humpback.db.models import (
    Album,
    Artist,
    MediaFile,
    OwnQueue,
    Track,
    TrackAnalysis,
    UserItemState,
)
from humpback.db.models.base import utcnow
from humpback.errors import LibraryError

REFERENCE_LUFS = -18.0
KEEP_DAYS = 30  # a queue nobody has played from for this long is forgotten
PLAYLIST = re.compile(r"^server://[^/]+/[^/]+/playlists/(\d+)/items$")
METADATA = re.compile(r"^server://[^/]+/[^/]+/library/metadata/(\d+(?:,\d+)*)$")
# What a file's sound is stored as when only its name says (read before the scan noted it).
BY_SUFFIX = {"flac": "flac", "mp3": "mp3", "opus": "opus", "ogg": "vorbis", "wav": "pcm"}


def _gone() -> LibraryError:
    return LibraryError("No such queue", 404)


# --- what plays ---------------------------------------------------------------------------


async def tracks_of(db: AsyncSession, library_id: int, user_id: int, uri: str) -> list[int]:
    """The tracks a source stands for, in playing order: tracks as given (twice if given
    twice), an album's by disc and number, an artist's album by album, a playlist of the
    person's own in its order. Anything else Plex could play (its stations, mixes,
    collections) isn't here."""
    listed = PLAYLIST.match(uri)
    if listed:
        return await own_playlists.track_keys(db, library_id, user_id, int(listed[1]))
    found = METADATA.match(uri)
    if not found:
        raise LibraryError("Not something this library can play", 404)
    keys = [int(k) for k in found[1].split(",")]
    tracks = set(
        await db.scalars(
            select(Track.item_key).where(Track.library_id == library_id, Track.item_key.in_(keys))
        )
    )
    out: list[int] = []
    for key in keys:
        if key in tracks:
            out.append(key)
            continue
        rows = await db.execute(
            select(Track.item_key)
            .outerjoin(
                Album,
                and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
            )
            .where(
                Track.library_id == library_id,
                (Track.album_item_key == key) | (Track.artist_item_key == key),
            )
            .order_by(
                Album.year.nulls_last(),
                Album.title,
                Track.album_item_key,
                Track.disc.nulls_first(),
                Track.number.nulls_last(),
                Track.title,
            )
        )
        out.extend(rows.scalars())
    return out


# --- the queue's row ----------------------------------------------------------------------


async def queue_row(
    db: AsyncSession, library_id: int, user_id: int, queue_id: int, *, change: bool = False
) -> OwnQueue:
    stmt = select(OwnQueue).where(
        OwnQueue.id == queue_id, OwnQueue.library_id == library_id, OwnQueue.user_id == user_id
    )
    if change:  # (held, and as it is now: not as this session last read it)
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    queue = await db.scalar(stmt)
    if queue is None:
        raise _gone()
    return queue


def _ids(queue: OwnQueue) -> list[int]:
    return [int(item_id) for item_id, _ in queue.items]


def _place(queue: OwnQueue, item_id: int) -> int:
    try:
        return _ids(queue).index(item_id)
    except ValueError:
        raise LibraryError("No such item in the queue", 404) from None


def _changed(queue: OwnQueue, items: list[Any]) -> None:
    queue.items = items  # (a new list: that's how the column knows it changed)
    touched(queue)


def touched(queue: OwnQueue) -> None:
    """Something the players show changed (its tracks, or the DJ on it): a new version, so
    every player reads the queue again."""
    queue.version += 1
    queue.used_at = utcnow()


async def create(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    uri: str,
    *,
    shuffle: bool = False,
    start_key: int | None = None,
) -> dict[str, Any]:
    keys = await tracks_of(db, library_id, user_id, uri)
    if not keys:
        raise LibraryError("Nothing to play", 404)
    await db.execute(
        delete(OwnQueue).where(
            OwnQueue.user_id == user_id, OwnQueue.used_at < utcnow() - dt.timedelta(days=KEEP_DAYS)
        )
    )
    items = [[i, key] for i, key in enumerate(keys, start=1)]
    start = next((item for item in items if item[1] == start_key), None)
    unshuffled = None
    if shuffle:
        unshuffled = [item[0] for item in items]
        random.shuffle(items)
        if start is not None:  # (the one asked for plays first, the rest after it)
            items.remove(start)
            items.insert(0, start)
    queue = OwnQueue(
        library_id=library_id,
        user_id=user_id,
        version=1,
        selected_item_id=(start or items[0])[0],
        shuffled=shuffle,
        next_item_id=len(items) + 1,
        items=items,
        unshuffled=unshuffled,
        used_at=utcnow(),
    )
    db.add(queue)
    await db.flush()
    return await container(db, queue, user_id)


async def read(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    queue_id: int,
    *,
    center: int | None = None,
    window: int = 30,
) -> dict[str, Any]:
    queue = await queue_row(db, library_id, user_id, queue_id)
    return await container(db, queue, user_id, center=center, window=window)


async def add(
    db: AsyncSession, library_id: int, user_id: int, queue_id: int, uri: str, *, after: int | None
) -> dict[str, Any]:
    """Put a source's tracks in after item `after`, or at the end."""
    keys = await tracks_of(db, library_id, user_id, uri)
    if not keys:
        raise LibraryError("Nothing to add", 404)
    queue = await queue_row(db, library_id, user_id, queue_id, change=True)
    new = put_in(queue, keys, after)
    out = await container(db, queue, user_id, center=new[-1], window=len(new) + 10)
    out["playQueueLastAddedItemID"] = new[-1]
    out["playQueueAddedItemIDs"] = new
    return out


def put_in(
    queue: OwnQueue, keys: list[int], after: int | None, mark: str | None = None
) -> list[int]:
    """Put tracks into a queue (its row held for the change) after item `after`, or at the
    end, in this order; `mark`: who put them in (humpback.player.queue_djs). Returns their item
    ids."""
    new = [[queue.next_item_id + i, key] for i, key in enumerate(keys)]
    queue.next_item_id += len(new)
    items = list(queue.items)
    at = _place(queue, after) + 1 if after is not None else len(items)
    items[at:at] = new
    if queue.unshuffled is not None:
        # (Unshuffled, they're where they were put too: after the same item, or at the end.)
        was = list(queue.unshuffled)
        there = was.index(after) + 1 if after in was else len(was)
        was[there:there] = [item[0] for item in new]
        queue.unshuffled = was
    _changed(queue, items)
    if mark is not None:
        queue.marks = {**queue.marks, **{str(item_id): mark for item_id, _ in new}}
    if queue.selected_item_id is None:
        queue.selected_item_id = new[0][0]
    return [item_id for item_id, _ in new]


async def move(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    queue_id: int,
    item_id: int,
    *,
    after: int | None,
) -> dict[str, Any]:
    """An item after another, or (None) to the start."""
    queue = await queue_row(db, library_id, user_id, queue_id, change=True)
    items = list(queue.items)
    item = items.pop(_place(queue, item_id))
    at = [int(i) for i, _ in items].index(after) + 1 if after is not None else 0
    items.insert(at, item)
    _changed(queue, items)
    return await container(db, queue, user_id, center=item_id)


async def shuffle(
    db: AsyncSession, library_id: int, user_id: int, queue_id: int, on: bool
) -> dict[str, Any]:
    """Shuffle what's after the playing track (what's played stays as it was), or put the
    queue back in the order it had."""
    queue = await queue_row(db, library_id, user_id, queue_id, change=True)
    items = list(queue.items)
    if on:
        if queue.unshuffled is None:
            queue.unshuffled = _ids(queue)
        played = _place(queue, queue.selected_item_id) + 1 if queue.selected_item_id else 0
        rest = items[played:]
        random.shuffle(rest)
        items = items[:played] + rest
    elif queue.unshuffled is not None:
        order = {int(item_id): at for at, item_id in enumerate(queue.unshuffled)}
        items.sort(key=lambda item: order.get(int(item[0]), len(order)))
        queue.unshuffled = None
    queue.shuffled = on
    _changed(queue, items)
    return await container(db, queue, user_id)


async def remove(
    db: AsyncSession, library_id: int, user_id: int, queue_id: int, item_id: int
) -> None:
    take_out(await queue_row(db, library_id, user_id, queue_id, change=True), [item_id])


def take_out(queue: OwnQueue, item_ids: list[int]) -> None:
    """Take items out of a queue (its row held for the change)."""
    for item_id in item_ids:
        at = _place(queue, item_id)
        items = list(queue.items)
        del items[at]
        if queue.unshuffled is not None:
            queue.unshuffled = [i for i in queue.unshuffled if i != item_id]
        if queue.selected_item_id == item_id:  # (the next one, or the one before at the end)
            queue.selected_item_id = items[min(at, len(items) - 1)][0] if items else None
        _changed(queue, items)
    gone = {str(i) for i in item_ids}
    if gone & set(queue.marks):
        queue.marks = {i: by for i, by in queue.marks.items() if i not in gone}


# --- what's sent ----------------------------------------------------------------------------


def _gain(lufs: Any) -> float | None:
    return round(REFERENCE_LUFS - float(lufs), 2) if isinstance(lufs, int | float) else None


async def _album_loudness(db: AsyncSession, library_id: int, albums: set[int]) -> dict[int, float]:
    """Each album's loudness: its analysed tracks' together, each by its length."""
    if not albums:
        return {}
    rows = await db.execute(
        select(
            Track.album_item_key,
            Track.duration_ms,
            TrackAnalysis.measures["loudness_lufs"].as_float(),
        )
        .join(
            TrackAnalysis,
            and_(
                TrackAnalysis.library_id == Track.library_id,
                TrackAnalysis.item_key == Track.item_key,
            ),
        )
        .where(Track.library_id == library_id, Track.album_item_key.in_(albums))
    )
    power: dict[int, float] = {}
    length: dict[int, float] = {}
    for album, duration_ms, lufs in rows:
        if lufs is None or not duration_ms:
            continue
        power[album] = power.get(album, 0.0) + duration_ms * 10 ** (lufs / 10)
        length[album] = length.get(album, 0.0) + duration_ms
    return {album: 10 * math.log10(power[album] / length[album]) for album in power}


def _described(
    item_id: int,
    track: Track,
    album: Album | None,
    artist: Artist | None,
    rating: float | None,
    file: tuple[str | None, dict[str, Any] | None],
    lufs: float | None,
    album_lufs: float | None,
) -> dict[str, Any]:
    suffix, audio = file
    audio = audio or {}
    codec = audio.get("codec") or BY_SUFFIX.get(suffix or track.file_format or "")
    bitrate = audio.get("bitrate")
    if not bitrate and track.file_size and track.duration_ms:
        bitrate = round(track.file_size * 8 / track.duration_ms)  # (its average, kbps)
    stream = {
        "streamType": 2,
        "codec": codec,
        "bitrate": bitrate,
        "samplingRate": audio.get("sample_rate"),
        "bitDepth": audio.get("bits"),
        "loudness": lufs,
        "gain": _gain(lufs),
        "albumGain": _gain(album_lufs),
    }
    return {
        "playQueueItemID": item_id,
        "ratingKey": track.item_key,
        "title": track.title,
        "originalTitle": track.original_title,
        "grandparentTitle": artist.title if artist else None,
        "parentTitle": album.title if album else None,
        "parentRatingKey": track.album_item_key,
        "grandparentRatingKey": track.artist_item_key,
        "duration": track.duration_ms,
        "thumb": track.thumb,
        "parentThumb": album.thumb if album else None,
        "userRating": rating,
        "Media": [
            {
                "container": suffix or track.file_format,
                "audioCodec": codec,
                "bitrate": bitrate,
                "Part": [{"Stream": [{k: v for k, v in stream.items() if v is not None}]}],
            }
        ],
    }


async def describe(
    db: AsyncSession, library_id: int, user_id: int, shown: list[tuple[int, int]]
) -> list[dict[str, Any]]:
    """Tracks (item id, track key) described as Plex describes a queue's: what they are, their
    format and levels, and the person's rating. A track whose file has gone is left out."""
    keys = {key for _, key in shown}
    sid = library_id
    rows = await db.execute(
        select(
            Track,
            Album,
            Artist,
            UserItemState.user_rating,
            MediaFile.format,
            MediaFile.audio,
            TrackAnalysis.measures["loudness_lufs"].as_float(),
        )
        .outerjoin(Album, and_(Album.library_id == sid, Album.item_key == Track.album_item_key))
        .outerjoin(Artist, and_(Artist.library_id == sid, Artist.item_key == Track.artist_item_key))
        .outerjoin(
            UserItemState,
            and_(
                UserItemState.user_id == user_id,
                UserItemState.library_id == sid,
                UserItemState.item_key == Track.item_key,
            ),
        )
        .outerjoin(
            MediaFile, and_(MediaFile.library_id == sid, MediaFile.item_key == Track.item_key)
        )
        .outerjoin(
            TrackAnalysis,
            and_(TrackAnalysis.library_id == sid, TrackAnalysis.item_key == Track.item_key),
        )
        .where(Track.library_id == sid, Track.item_key.in_(keys))
    )
    found = {row[0].item_key: row for row in rows}
    albums = await _album_loudness(
        db, sid, {t.album_item_key for t, *_ in found.values() if t.album_item_key}
    )
    metadata = []
    for item_id, key in shown:
        if key not in found:  # (its file has gone since: not in what's sent)
            continue
        track, album, artist, rating, suffix, audio, lufs = found[key]
        metadata.append(
            _described(
                item_id,
                track,
                album,
                artist,
                rating,
                (suffix, audio),
                lufs,
                albums.get(track.album_item_key or 0),
            )
        )
    return metadata


async def container(
    db: AsyncSession,
    queue: OwnQueue,
    user_id: int,
    *,
    center: int | None = None,
    window: int = 30,
) -> dict[str, Any]:
    """Part of the queue as Plex sends one: `window` tracks either side of item `center` (or of
    the playing one)."""
    ids = _ids(queue)
    middle = center if center is not None else queue.selected_item_id
    at = ids.index(middle) if middle in ids else 0
    shown = queue.items[max(0, at - window) : at + window + 1]
    metadata = [
        described | {"addedBy": queue.marks.get(str(described["playQueueItemID"]))}
        for described in await describe(
            db, queue.library_id, user_id, [(int(item_id), int(key)) for item_id, key in shown]
        )
    ]
    return {
        "playQueueID": queue.id,
        "playQueueVersion": queue.version,
        "playQueueSelectedItemID": queue.selected_item_id,
        "playQueueTotalCount": len(ids),
        "playQueueShuffled": queue.shuffled,
        "Metadata": metadata,
        # (Humpback's own: what plays it, and where the bridge found two close enough.)
        "station": queue.station,
        "dj": queue.dj,
        "close": queue.close,
    }
