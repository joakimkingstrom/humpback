"""Play queues for the player (kept in the database: humpback.own_queues), read in the
shape they're answered in, and putting tracks into them.

Tracks put in together land in the order given, in one go. One writer at a time changes a
queue (a lock per queue, across the web app's processes).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from humpback import shared
from humpback.errors import LibraryError
from humpback.library_client import LibraryClient

LIBRARY = "com.plexapp.plugins.library"


def library_uri(machine_id: str, path: str) -> str:
    return f"server://{machine_id}/{LIBRARY}{path}"


def songs_uri(machine_id: str, item_keys: list[int]) -> str:
    return library_uri(machine_id, "/library/metadata/" + ",".join(str(k) for k in item_keys))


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
    item_key: int
    title: str
    artist: str | None
    album: str | None
    album_item_key: int | None
    artist_item_key: int | None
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
    added_by: str = "you"
    requested: bool = False


# Who put an item in, as the queue's marks have it (humpback.player.queue_djs), as it's sent:
# a station's bridge is the DJ's. (A broadcast's request is "you", as you let it in.)
ADDED_BY = {"station": "station", "station-dj": "dj", "dj": "dj", "moar": "moar"}


def queue_item(item: dict[str, Any]) -> QueueItem:
    media, _part, stream = _audio_stream(item)
    return QueueItem(
        item_id=int(item["playQueueItemID"]),
        item_key=int(item["ratingKey"]),
        title=str(item.get("title") or ""),
        artist=item.get("originalTitle") or item.get("grandparentTitle"),
        album=item.get("parentTitle"),
        album_item_key=_int(item.get("parentRatingKey")),
        artist_item_key=_int(item.get("grandparentRatingKey")),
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
        added_by=ADDED_BY.get(str(item.get("addedBy")), "you"),
        requested=item.get("addedBy") == "request",
    )


@dataclass
class Queue:
    queue_id: int
    version: int
    selected_item_id: int | None
    total: int
    shuffled: bool
    items: list[QueueItem]
    station: dict[str, Any] | None = None
    dj: str | None = None
    close: list[tuple[int, int]] = field(default_factory=list)


def queue_of(container: dict[str, Any]) -> Queue:
    return Queue(
        queue_id=int(container["playQueueID"]),
        version=int(container.get("playQueueVersion") or 1),
        selected_item_id=_int(container.get("playQueueSelectedItemID")),
        total=int(container.get("playQueueTotalCount") or 0),
        shuffled=bool(container.get("playQueueShuffled")),
        items=[queue_item(i) for i in container.get("Metadata", []) if "playQueueItemID" in i],
        station=container.get("station"),
        dj=container.get("dj"),
        close=[(int(a), int(b)) for a, b in container.get("close") or []],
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


async def insert_in_order(
    client: LibraryClient,
    server: str,
    machine_id: str,
    queue_id: int,
    item_keys: list[int],
    *,
    after: int | None,
    player: str,
) -> list[int]:
    """Put tracks into a queue, in the order given: after item `after` (with them following
    each other, then whatever came after it), or at the end. Returns their item ids."""
    async with queue_lock(server, queue_id):
        container = await client.play_queue_add(
            queue_id, songs_uri(machine_id, item_keys), after=after, player=player
        )
    added = [int(i) for i in container.get("playQueueAddedItemIDs") or []]
    if not added:
        raise LibraryError("Nothing was added", 404)
    return added
