"""The DJs on a play queue, kept here rather than in each player: a station of Humpback's
kept ten tracks ahead, the DJ on anything (or a station's own, when it's one that plays
along) putting its tracks in as each of yours starts, and MOAR!.

The queue row (humpback.own_queues) knows what plays it: a station (what it is, when it
started, what it has picked) or a DJ on anything, who put each item in, and where the bridge
found two already close enough. The timeline drives it: when the player says a track started,
the DJ's tracks go in after it and a station tops itself up. The player reads the queue again
when its version changes, so the browser and the phone play the same queue the same way."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_queues
from humpback.api.schemas.player import GuestDj, QueueStationIn, StationSpec, StationTune
from humpback.db.models import LibraryConnection, OwnQueue
from humpback.db.models.base import utcnow
from humpback.errors import LibraryError
from humpback.player import guest_dj, moar, radio
from humpback.player.own_ears import OwnEars
from humpback.player.queues import queue_lock, songs_uri
from humpback.plex.server import AnyClient

# The fewest tracks a station keeps ahead of the one playing (the queue shows twelve): more for
# someone whose app downloads more in advance (`Djs.ahead`).
AHEAD = 10
KEEP = 500  # the most a station remembers having picked, and the items seen to as they started
# Put in by a DJ or MOAR!: not one of yours (nor the station's), so no DJ plays along after it.
NOT_YOURS = ("dj", "station-dj", "moar")
# A station's own tracks, taken out when its dials turn (its bridge's too).
STATIONS = ("station", "station-dj")


@dataclass
class Djs:
    """Who is playing, and what the DJs pick with."""

    client: AnyClient
    conn: LibraryConnection
    user_id: int
    bridge: tuple[int, int]  # the fewest and most the bridge puts in (Settings → Play)
    data_dir: Path
    ahead: int = AHEAD  # how many tracks a station keeps ahead of the one playing

    def own(self, db: AsyncSession) -> OwnEars:
        return OwnEars(db, self.data_dir, self.conn.library_id, self.user_id)


def plays_along(dj: str | None) -> str | None:
    """A station's DJ that plays along as on anything else (the radio does the bridge and the
    energy arc itself, as it picks)."""
    return None if dj in (None, "none", "bridge", "arc") else dj


def playing_dj(queue: OwnQueue) -> str | None:
    """The DJ that plays along: a station's own, when it's one of those, else the DJ on
    anything."""
    return plays_along(queue.station["spec"].get("dj")) if queue.station else queue.dj


async def _row(db: AsyncSession, djs: Djs, queue_id: int, *, change: bool = False) -> OwnQueue:
    return await own_queues.queue_row(db, djs.conn.library_id, djs.user_id, queue_id, change=change)


def _lock(djs: Djs, queue_id: int) -> Any:
    """One DJ at work on a queue at a time (across processes); the person's own changes
    don't wait for it."""
    return queue_lock(f"djs:{djs.conn.library_id}", queue_id)


def _ids(queue: OwnQueue) -> list[int]:
    return [int(i) for i, _ in queue.items]


def _after_playing(queue: OwnQueue) -> list[tuple[int, int]]:
    """The items after the playing one, with their tracks."""
    items = [(int(i), int(k)) for i, k in queue.items]
    at = next((n for n, (i, _) in enumerate(items) if i == queue.selected_item_id), -1)
    return items[at + 1 :]


# --- starting ---------------------------------------------------------------------------------


async def start_station(
    db: AsyncSession, djs: Djs, station: QueueStationIn, keys: list[int], machine_id: str
) -> int | None:
    """A queue playing a station: from `keys` (carrying on from a saved session), else from
    one track it picks (so it plays sooner: the rest come once it does). Returns the queue,
    or None when the station has nothing to play."""
    bridges: set[int] = set()
    if not keys:
        songs = await radio.next_songs(
            db,
            djs.client,
            djs.conn,
            djs.user_id,
            station.spec,
            station.played,
            1,
            station.elapsed_s,
            bridge=djs.bridge,
            own=djs.own(db),
        )
        keys = [s.item_key for s in songs]
        bridges = {s.item_key for s in songs if s.bridge}
    if not keys:
        return None
    made = await own_queues.create(
        db, djs.conn.library_id, djs.user_id, songs_uri(machine_id, keys)
    )
    queue = await _row(db, djs, int(made["playQueueID"]), change=True)
    started = utcnow() - dt.timedelta(seconds=station.elapsed_s)
    queue.station = {
        "id": station.id,
        "name": station.name,
        "spec": station.spec.model_dump(mode="json"),
        "rules": station.rules.model_dump(mode="json"),
        "started_at": started.isoformat(),
        "played": [*station.played, *(k for k in keys if k not in station.played)][-KEEP:],
        "turned": 0,
    }
    queue.marks = {str(i): "station-dj" if int(k) in bridges else "station" for i, k in queue.items}
    await db.commit()
    return queue.id


async def play_along(db: AsyncSession, djs: Djs, queue_id: int, dj: str | None) -> None:
    """A new queue (not a station's): the person's DJ on anything plays along."""
    if dj is None:
        return
    queue = await _row(db, djs, queue_id, change=True)
    queue.dj = dj
    await db.commit()


# --- as a track starts ------------------------------------------------------------------------


async def started(db: AsyncSession, djs: Djs, queue_id: int, item_id: int) -> int | None:
    """The player says item `item_id` is playing: the first time, the DJ's tracks go in after
    it and a station is topped up. Returns the queue's version after (None: no queue)."""
    try:
        queue = await _row(db, djs, queue_id, change=True)
    except LibraryError:
        return None
    if item_id not in _ids(queue):
        version = queue.version
        await db.rollback()
        return version
    queue.selected_item_id = item_id
    new = item_id not in queue.dj_done
    if new:
        queue.dj_done = [*queue.dj_done, item_id][-KEEP:]
    busy = new and (queue.station is not None or playing_dj(queue) is not None)
    await db.commit()
    if busy:
        async with _lock(djs, queue_id):
            await top_up(db, djs, queue_id)
            await dj_after(db, djs, queue_id, item_id)
    return (await _row(db, djs, queue_id)).version


def _dj_after(queue: OwnQueue, item_id: int) -> str | None:
    """The DJ whose tracks go in after this item. The radio does the bridge itself as it picks,
    but not between tracks it picked before the bridge was put on: those get theirs here."""
    if queue.station and item_id in queue.station.get("unbridged", []):
        return "bridge"
    return playing_dj(queue)


async def dj_after(db: AsyncSession, djs: Djs, queue_id: int, item_id: int) -> None:
    """The DJ that plays along: its tracks go in right after one of yours (or the station's)
    that started, on the way to the next of yours."""
    queue = await _row(db, djs, queue_id)
    dj = _dj_after(queue, item_id)
    if dj is None or queue.marks.get(str(item_id)) in NOT_YOURS or item_id not in _ids(queue):
        return
    items = [(int(i), int(k)) for i, k in queue.items]
    at = _ids(queue).index(item_id)
    # The next of yours (or the station's): what the bridge leads to.
    yours = [(i, k) for i, k in items[at + 1 :] if queue.marks.get(str(i)) not in NOT_YOURS]
    next_id, next_key = yours[0] if yours else (None, None)
    rules = None
    if queue.station is not None:  # (it follows the station's rules, loosely)
        spec = StationSpec.model_validate(queue.station["spec"])
        rules = await radio.rules_for_djs(db, djs.conn, djs.user_id, spec)
    answer = await guest_dj.guest_songs(
        db,
        djs.client,
        djs.conn,
        djs.user_id,
        cast(GuestDj, dj),
        items[at][1],
        next_key,
        [k for _, k in items],
        bridge=djs.bridge,
        own=djs.own(db),
        rules=rules,
    )
    queue = await _row(db, djs, queue_id, change=True)
    ids = _ids(queue)
    if _dj_after(queue, item_id) != dj or item_id not in ids:  # (changed while it picked)
        await db.rollback()
        return
    if answer.close and next_id is not None and next_id in ids:
        queue.close = [*queue.close, [item_id, next_id]]
    if answer.songs:
        own_queues.put_in(queue, [s.item_key for s in answer.songs], item_id, mark="dj")
    await db.commit()


async def top_up(db: AsyncSession, djs: Djs, queue_id: int, *, force: bool = False) -> None:
    """A station keeps `djs.ahead` tracks ahead of the one playing, going on from what it has picked
    and what's in the queue (MOAR!'s and yours too), the last the track to go on from."""
    queue = await _row(db, djs, queue_id)
    station = queue.station
    if station is None:
        return
    ahead = len(_after_playing(queue))
    if ahead >= djs.ahead and not force:
        return
    in_queue = [int(k) for _, k in queue.items]
    there = set(in_queue)
    history = [*(k for k in station["played"] if k not in there), *in_queue][-KEEP:]
    on_for = utcnow() - dt.datetime.fromisoformat(station["started_at"])
    elapsed = int(on_for.total_seconds()) + ahead * radio.SONG_S
    songs = await radio.next_songs(
        db,
        djs.client,
        djs.conn,
        djs.user_id,
        StationSpec.model_validate(station["spec"]),
        history,
        max(1, djs.ahead - ahead),
        max(0, elapsed),
        bridge=djs.bridge,
        own=djs.own(db),
    )
    if not songs:
        return
    queue = await _row(db, djs, queue_id, change=True)
    if queue.station is None or queue.station.get("turned") != station.get("turned"):
        await db.rollback()  # (tuned or stopped while it picked)
        return
    keys = [s.item_key for s in songs]
    added = own_queues.put_in(queue, keys, None, mark="station")
    bridges = {str(i) for i, s in zip(added, songs, strict=True) if s.bridge}
    if bridges:
        queue.marks = {i: "station-dj" if i in bridges else by for i, by in queue.marks.items()}
    queue.station = {**queue.station, "played": [*queue.station["played"], *keys][-KEEP:]}
    await db.commit()


# --- changing what plays ----------------------------------------------------------------------


async def tune(db: AsyncSession, djs: Djs, queue_id: int, turned: StationTune) -> bool:
    """Turn the playing station's dials: the tracks it picked further ahead go (the next one
    stays, already on its way; so do MOAR!'s and yours), and new ones come, leaning the new way.
    Or change its DJ: only the last one's tracks still to come go, and the new one starts with
    what's playing now, among the tracks the station had picked. (But the energy arc is all in
    what's picked: with it, new ones come too.) False: it isn't a station's queue."""
    async with _lock(djs, queue_id):
        queue = await _row(db, djs, queue_id, change=True)
        if queue.station is None:
            await db.rollback()
            return False
        spec = StationSpec.model_validate(queue.station["spec"])
        changes = {name: getattr(turned, name) for name in turned.model_fields_set}
        new_dj = "dj" in changes and changes["dj"] is not None and changes["dj"] != spec.dj
        for name in ("dials", "own_dials", "dj"):  # (None: not changed; no instrument is None)
            if changes.get(name) is None:
                changes.pop(name, None)
        if turned.dials is not None:  # (an older app doesn't know every dial: those stay)
            sent = {name: getattr(turned.dials, name) for name in turned.dials.model_fields_set}
            changes["dials"] = spec.dials.model_copy(update=sent)
        spec = spec.model_copy(update=changes)
        again = turned.model_fields_set != {"dj"} or (new_dj and spec.dj == "arc")
        after = _after_playing(queue)
        drop = [i for i, _ in after if new_dj and queue.marks.get(str(i)) in ("dj", "station-dj")]
        if again:
            theirs = [i for i, _ in after[1:] if queue.marks.get(str(i)) in STATIONS]
            drop += [i for i in theirs if i not in drop]
        gone = {k for i, k in after if i in drop}
        if new_dj:
            queue.dj_done, queue.close = [], []
        own_queues.take_out(queue, drop)
        playing = queue.selected_item_id
        ahead = [i for i, _ in _after_playing(queue)]
        unbridged = queue.station.get("unbridged", [])
        if new_dj:
            unbridged = [playing, *ahead] if spec.dj == "bridge" else []
        queue.station = {
            **queue.station,
            "spec": spec.model_dump(mode="json"),
            "played": [k for k in queue.station["played"] if k not in gone],
            "turned": int(queue.station.get("turned") or 0) + 1,
            # (Not the last there is: the radio leads on from that one as it picks.)
            "unbridged": [i for i in unbridged if i in [playing, *ahead][:-1]],
        }
        if new_dj and playing is not None:
            queue.dj_done = [playing]
        await db.commit()
        if new_dj and playing is not None:
            await dj_after(db, djs, queue_id, playing)
        await top_up(db, djs, queue_id, force=again)
    return True


async def set_dj(db: AsyncSession, djs: Djs, queue_id: int, dj: str | None) -> None:
    """The DJ on what's playing: it starts with what's playing now. A different DJ (or none)
    first takes out the tracks the last one put in that haven't played yet; the one playing
    stays. (A station plays with its own DJ: the one on anything waits for what's next.)"""
    async with _lock(djs, queue_id):
        queue = await _row(db, djs, queue_id, change=True)
        was = queue.dj
        queue.dj = dj
        if was != dj:  # (the players playing it show the DJ too)
            own_queues.touched(queue)
        if queue.station is None:
            if was != dj:
                queue.close = []
            if was is not None and was != dj:
                own_queues.take_out(
                    queue, [i for i, _ in _after_playing(queue) if queue.marks.get(str(i)) == "dj"]
                )
            playing = queue.selected_item_id
            queue.dj_done = [playing] if playing is not None else []
        await db.commit()
        if dj is not None and queue.station is None and queue.selected_item_id is not None:
            await dj_after(db, djs, queue_id, queue.selected_item_id)


async def add_moar(
    db: AsyncSession, djs: Djs, queue_id: int, mode: Literal["artist", "alike"], at: float
) -> moar.Pick | None:
    """MOAR!: one more track like the playing one (by the person's MOAR! settings), right
    after it and any MOAR! put in before, in that order. None: nothing new to add."""
    queue = await _row(db, djs, queue_id)
    playing = queue.selected_item_id
    items = [(int(i), int(k)) for i, k in queue.items]
    key = next((k for i, k in items if i == playing), None)
    if playing is None or key is None:
        return None
    found = await moar.pick(
        db,
        djs.client,
        djs.conn,
        djs.user_id,
        key,
        mode,
        at,
        {k for _, k in items},
        own=djs.own(db),
    )
    if found is None:
        return None
    queue = await _row(db, djs, queue_id, change=True)
    after = queue.selected_item_id
    for i, _ in _after_playing(queue):
        if queue.marks.get(str(i)) != "moar":
            break
        after = i
    own_queues.put_in(queue, [found.item_key], after, mark="moar")
    await db.commit()
    return found
