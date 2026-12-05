"""Play queues for the player, kept by Plex (as Plexamp's are), and putting songs into them.

Songs put in together always land in the order given. Plexamp's DJ sometimes scrambles the
songs it puts between two others (0 - 7 - 2 - 5 - 9 where 0 - 2 - 5 - 7 - 9 was meant),
seemingly from adding them too fast. Here one writer at a time changes a queue (a lock per
queue), each song goes in after the one before it, waited for, and the queue is then read
back: anything out of place is moved, and checked again. Slower, but always right.

The locks are this process's: the API runs as one process (the worker doesn't touch queues).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from plekstender import shared
from plekstender.plex.server import PlexServerClient
from plekstender.plex.tv import PlexError

log = logging.getLogger(__name__)

LIBRARY = "com.plexapp.plugins.library"


class QueueOrderError(PlexError):
    """The songs couldn't be put in order (Plex kept moving them)."""


def library_uri(machine_id: str, path: str) -> str:
    return f"server://{machine_id}/{LIBRARY}{path}"


def songs_uri(machine_id: str, rating_keys: list[int]) -> str:
    return library_uri(machine_id, "/library/metadata/" + ",".join(str(k) for k in rating_keys))


# --- what a queue's songs carry --------------------------------------------------------


def parse_ramp(value: Any) -> list[tuple[float, float]]:
    """A loudness ramp, "db seconds;db seconds;…" (the level as an intro rises, or as an
    ending falls, from the start or back from the end), as (dB, seconds) pairs."""
    if not isinstance(value, str):
        return []
    out = []
    for pair in value.split(";"):
        parts = pair.split()
        if len(parts) != 2:
            continue
        try:
            out.append((float(parts[0]), float(parts[1])))
        except ValueError:
            continue
    return out


def _audio_stream(item: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    media = (item.get("Media") or [{}])[0]
    part = (media.get("Part") or [{}])[0]
    stream: dict[str, Any] = next(
        (s for s in part.get("Stream", []) if s.get("streamType") == 2), {}
    )
    return media, part, stream


def _float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except TypeError, ValueError:
        return None


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except TypeError, ValueError:
        return None


@dataclass
class QueueItem:
    item_id: int
    rating_key: int
    title: str
    artist: str | None
    album: str | None
    album_rating_key: int | None
    artist_rating_key: int | None
    duration_ms: int | None
    thumb: str | None
    user_rating: float | None
    codec: str | None
    container: str | None
    bitrate: int | None
    sampling_rate: int | None
    bit_depth: int | None
    loudness: float | None
    gain: float | None
    peak: float | None
    album_gain: float | None
    album_peak: float | None
    start_ramp: list[tuple[float, float]] = field(default_factory=list)
    end_ramp: list[tuple[float, float]] = field(default_factory=list)


def queue_item(item: dict[str, Any]) -> QueueItem:
    media, _part, stream = _audio_stream(item)
    return QueueItem(
        item_id=int(item["playQueueItemID"]),
        rating_key=int(item["ratingKey"]),
        title=str(item.get("title") or ""),
        artist=item.get("originalTitle") or item.get("grandparentTitle"),
        album=item.get("parentTitle"),
        album_rating_key=_int(item.get("parentRatingKey")),
        artist_rating_key=_int(item.get("grandparentRatingKey")),
        duration_ms=_int(item.get("duration")),
        thumb=item.get("parentThumb") or item.get("thumb"),
        user_rating=_float(item.get("userRating")),
        codec=stream.get("codec") or media.get("audioCodec"),
        container=media.get("container"),
        bitrate=_int(stream.get("bitrate") or media.get("bitrate")),
        sampling_rate=_int(stream.get("samplingRate")),
        bit_depth=_int(stream.get("bitDepth")),
        loudness=_float(stream.get("loudness")),
        gain=_float(stream.get("gain")),
        peak=_float(stream.get("peak")),
        album_gain=_float(stream.get("albumGain")),
        album_peak=_float(stream.get("albumPeak")),
        start_ramp=parse_ramp(stream.get("startRamp")),
        end_ramp=parse_ramp(stream.get("endRamp")),
    )


@dataclass
class Queue:
    queue_id: int
    version: int
    selected_item_id: int | None
    total: int
    shuffled: bool
    items: list[QueueItem]


def queue_of(container: dict[str, Any]) -> Queue:
    return Queue(
        queue_id=int(container["playQueueID"]),
        version=int(container.get("playQueueVersion") or 1),
        selected_item_id=_int(container.get("playQueueSelectedItemID")),
        total=int(container.get("playQueueTotalCount") or 0),
        shuffled=bool(container.get("playQueueShuffled")),
        items=[queue_item(i) for i in container.get("Metadata", []) if "playQueueItemID" in i],
    )


# --- one writer per queue ---------------------------------------------------------------

_locks: dict[tuple[str, int], asyncio.Lock] = {}


@asynccontextmanager
async def queue_lock(server: str, queue_id: int) -> AsyncIterator[None]:
    """One writer at a time for one queue on one server: within this process (a lock of its
    own: the ones nobody holds are let go of now and then, so this doesn't grow), and across
    the web app's processes (`shared.lock`), since two requests from one player can land in
    two of them."""
    if len(_locks) > 512:
        for k in [k for k, held in _locks.items() if not held.locked()]:
            del _locks[k]
    async with _locks.setdefault((server, queue_id), asyncio.Lock()):
        async with shared.lock(f"queue:{server}:{queue_id}"):
            yield


def _in_order(ids: list[int], wanted: list[int]) -> bool:
    """Whether `wanted` is in `ids` as one run, in that order."""
    if not wanted or wanted[0] not in ids:
        return False
    start = ids.index(wanted[0])
    return ids[start : start + len(wanted)] == wanted


# Reading towards a queue's end: this many items a step, at most this many steps.
END_STEP = 100
END_STEPS = 100


async def last_item(client: PlexServerClient, queue_id: int, *, player: str) -> int | None:
    """The queue's last item (None: it's empty). Read in steps from the selected one: windows
    centred on the last item seen, until nothing comes after it."""
    container = await client.play_queue(queue_id, window=END_STEP, player=player)
    last: int | None = None
    for _ in range(END_STEPS):
        ids = [int(i["playQueueItemID"]) for i in container.get("Metadata", [])]
        if not ids:
            return last
        after = ids[ids.index(last) + 1 :] if last in ids else ids
        if last is not None and not after:
            return last
        last = ids[-1]
        container = await client.play_queue(queue_id, center=last, window=END_STEP, player=player)
    return last


async def insert_in_order(
    client: PlexServerClient,
    server: str,
    machine_id: str,
    queue_id: int,
    rating_keys: list[int],
    *,
    after: int | None,
    player: str,
) -> list[int]:
    """Put songs into a queue, in the order given: after item `after` (with them following
    each other, then whatever came after it), or at the end. Returns their item ids.

    One at a time, each after the one put in before it, each waited for; then read back,
    and anything out of place moved after the song it should follow, and read back again."""
    async with queue_lock(server, queue_id):
        added: list[int] = []
        if after is None:
            # (Plex's own "at the end" puts them after whatever was added before, the songs
            # after that still to come: the end is after the last item.)
            after = await last_item(client, queue_id, player=player)
        anchor = after
        for key in rating_keys:
            container = await client.play_queue_add(
                queue_id, songs_uri(machine_id, [key]), after=anchor, player=player
            )
            new_id = _int(container.get("playQueueLastAddedItemID"))
            if new_id is None or not _is(container, new_id, key):
                # Plex's word for which item it added isn't always this song's: a station's
                # queue (Library Radio's) doesn't say, and sometimes it names an older item (one
                # played before, or another queue's), which mustn't be moved. It's the newest
                # item of this song (item ids only grow), around where it went.
                new_id = _newest(container, key)
                if new_id is None and anchor is not None:
                    around = await client.play_queue(
                        queue_id, center=anchor, window=10, player=player
                    )
                    new_id = _newest(around, key)
            if new_id is None:
                raise PlexError("Plex didn't say which item it added")
            added.append(new_id)
            anchor = new_id
        await _check_order(client, queue_id, after, added, player=player)
        return added


def _is(container: dict[str, Any], item_id: int, key: int) -> bool:
    """Whether item `item_id` is song `key`, as far as what Plex sent shows (an item it
    didn't send can't be told: not taken on trust)."""
    return any(
        _int(i.get("playQueueItemID")) == item_id and _int(i.get("ratingKey")) == key
        for i in container.get("Metadata", [])
    )


def _newest(container: dict[str, Any], key: int) -> int | None:
    """The queue item of song `key` added last (item ids only grow), in what Plex sent."""
    ids = [
        int(i["playQueueItemID"])
        for i in container.get("Metadata", [])
        if _int(i.get("ratingKey")) == key and _int(i.get("playQueueItemID")) is not None
    ]
    return max(ids, default=None)


async def _check_order(
    client: PlexServerClient,
    queue_id: int,
    after: int | None,
    added: list[int],
    *,
    player: str,
    tries: int = 3,
) -> None:
    wanted = ([after] if after is not None else []) + added
    for attempt in range(tries):
        window = len(added) + 8
        container = await client.play_queue(
            queue_id, center=wanted[0], window=window, player=player
        )
        ids = [int(i["playQueueItemID"]) for i in container.get("Metadata", [])]
        if _in_order(ids, wanted):
            return
        log.warning(
            "Play queue %s: songs out of order after adding (try %s), putting them right",
            queue_id,
            attempt + 1,
        )
        # Each song after the one it should follow, from the first on.
        for i, item_id in enumerate(added):
            follows = wanted[i] if after is not None else (added[i - 1] if i else None)
            if follows is None:
                continue
            here = ids.index(item_id) if item_id in ids else -1
            if here <= 0 or ids[here - 1] != follows:
                await client.play_queue_move(queue_id, item_id, after=follows, player=player)
                ids = [x for x in ids if x != item_id]
                ids.insert(ids.index(follows) + 1 if follows in ids else len(ids), item_id)
    raise QueueOrderError("the tracks couldn't be put in order")
