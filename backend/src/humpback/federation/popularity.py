"""How popular tracks are, shared over the open network by agreement.

A track's popularity is in no file, and no source can be asked without a key. So servers say
the numbers they have for a recording, and one is used here only where servers with standing
on several unrelated networks (humpback.federation.standing.AGREE) say about the same. It's a
number that moves, and servers got theirs at different times, so "the same" has a margin:
within a factor of MARGIN of the middle value. The middle of those is what's used, so one
server can't pull it anywhere.

Two numbers, never mixed, as they can't be compared (SOURCES):

- `popularity`: a count of listeners as a library got it from wherever it came from (Plex has
  Last.fm's).
- `listenbrainz`: ListenBrainz's, which are free to pass on (CC0), from servers that asked it
  with a token of their own (humpback.popularity_sources).

What a server asked Last.fm for with its own key is neither, and is never said, by itself or
as part of anything else: Last.fm's terms don't allow it (humpback.popularity_lastfm).

It goes by the same two switches as similar artists, styles and moods
(humpback.federation.said): what no source can be asked about. Only tracks with no
number of their own get one, marked in `network_filled`, and never said on as this
server's own word.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import random
import re
import statistics
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import bindparam, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from humpback import own_library
from humpback.config import Settings
from humpback.db.models import Library, NetworkFilled, NetworkPopularity, OpenServer, Peer, Track
from humpback.db.models.base import utcnow
from humpback.federation import open_network, said, signing, standing
from humpback.federation.keys import OurKey
from humpback.sync.popularity import recompute_popularity

log = logging.getLogger(__name__)

PATH = "/federation/open/popularity"
KIND = "popularity"
LISTENBRAINZ = "listenbrainz"
# Each source's name here (as `network_filled.kind`, and in the keys between paired servers),
# where an answer lists its numbers, and the tracks' column for them.
SOURCES: dict[str, tuple[str, InstrumentedAttribute[int | None]]] = {
    KIND: ("items", Track.popularity),
    LISTENBRAINZ: ("listenbrainz", Track.listenbrainz),
}
MBID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
LISTED = 5000  # recordings in an answer
MOST_A_KEY = 8  # servers whose number for one recording is kept
AGAIN_DAYS = 7  # before a bucket is asked of the same server again
MARGIN = 2.0  # how far from the middle value a number may be and still agree
MOST = 10**11  # no number is bigger
READ_AT_MOST = 2_000_000


def bucket(mbid: str) -> int:
    return hashlib.sha256(mbid.encode()).digest()[0]


def _filled(own: Library, source: str) -> Any:
    """Our tracks whose number by a source isn't this server's own: the network's, or a paired
    server's."""
    return select(NetworkFilled.item_key).where(
        NetworkFilled.library_id == own.id, NetworkFilled.kind == source
    )


def numbers(own: Library, source: str) -> Any:
    """Recording and number, for what this server has of its own by a source."""
    column = SOURCES[source][1]
    return (
        select(Track.mbid, func.max(column))
        .where(
            Track.library_id == own.id,
            Track.mbid.is_not(None),
            column.is_not(None),
            Track.item_key.not_in(_filled(own, source)),
        )
        .group_by(Track.mbid)
    )


def wanted(own: Library, source: str) -> Any:
    """The recordings this library has a use for: its tracks with no number of their own by a
    source."""
    column = SOURCES[source][1]
    return (
        select(Track.mbid)
        .where(
            Track.library_id == own.id,
            Track.mbid.is_not(None),
            column.is_(None) | Track.item_key.in_(_filled(own, source)),
        )
        .distinct()
    )


# --- giving -----------------------------------------------------------------------------------


class _Asks(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bucket: int = Field(ge=0, le=255)


async def give(
    db: AsyncSession,
    me: OurKey,
    *,
    method: str,
    path: str,
    query: str,
    body: bytes,
    headers: dict[str, str],
    now: float | None = None,
) -> dict[str, Any]:
    """A server of the open network asks for a bucket of the numbers this one has of its
    own. BadSignature, Busy, Stopped, said.NotGiven, or ValueError (not a bucket). The
    caller commits."""
    signer, told = await open_network.asker(
        db, me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        asks = _Asks.model_validate(told)
    except ValidationError as exc:
        raise ValueError("not a bucket") from exc
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    own = await own_library.find(db)
    if own is None or not (await said.switches(db))["give"]:
        raise said.NotGiven
    room, until = await open_network.left_for(db, row)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, 1, at, KIND) and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    in_bucket = func.get_byte(func.sha256(func.convert_to(Track.mbid, "UTF8")), 0)
    out: dict[str, Any] = {}
    for source, (listed, _) in SOURCES.items():
        rows = await db.execute(
            numbers(own, source).where(in_bucket == asks.bucket).order_by(Track.mbid).limit(LISTED)
        )
        out[listed] = [[mbid, int(n or 0)] for mbid, n in rows]
    await open_network.spend(db, len(json.dumps(out)))
    return out


# --- asking -----------------------------------------------------------------------------------


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[tuple[str, int]] = Field(max_length=LISTED)
    # (Not said by servers from before it was shared.)
    listenbrainz: list[tuple[str, int]] = Field(default=[], max_length=LISTED)


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> int:
    """After meeting a neighbour with standing here: ask it for one bucket of its numbers,
    and keep those this library has a use for. Returns how many were kept. The caller
    commits."""
    now = utcnow()
    if server.stopped_at is not None or not standing.has_standing(server, now):
        return 0
    if not (await said.switches(db))["take"]:
        return 0
    if await db.scalar(select(Peer.id).where(Peer.key_id == server.key_id)) is not None:
        return 0
    own = await own_library.find(db)
    if own is None:
        return 0
    want = {
        source: {str(m) for m in await db.scalars(wanted(own, source)) if MBID.match(str(m))}
        for source in SOURCES
    }
    if not any(want.values()):
        return 0
    asked: dict[str, Any] = dict(server.asked or {})
    again = now - dt.timedelta(days=AGAIN_DAYS)

    def due(b: int) -> bool:
        had = asked.get(f"p{b}")
        try:
            return had is None or dt.datetime.fromisoformat(str(had)) < again
        except ValueError:
            return True

    counts: dict[int, int] = {}
    for mbids in want.values():
        for mbid in mbids:
            counts[bucket(mbid)] = counts.get(bucket(mbid), 0) + 1
    open_ = [b for b in counts if due(b)]
    if not open_:
        return 0
    which = max(open_, key=lambda b: (counts[b], rng.random()))
    us = await open_network.us(db, settings, me)
    body = json.dumps({**us, "bucket": which}).encode()
    headers = signing.sign(me.private, me.id, method="POST", path=PATH, body=body, to=server.key_id)
    try:
        got = await http.post(
            f"{server.address}{PATH}",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        return 0
    if got.status_code in (429, 503):
        return 0  # (busy: asked again at a later meeting)
    asked[f"p{which}"] = now.isoformat()
    server.asked = asked
    if got.status_code != 200 or len(got.content) > READ_AT_MOST:
        return 0
    try:
        given = _Given.model_validate_json(got.content)
    except ValidationError:
        return 0
    full = {
        (str(mbid), source)
        for mbid, source in await db.execute(
            select(NetworkPopularity.mbid, NetworkPopularity.source)
            .where(NetworkPopularity.server != server.key_id)
            .group_by(NetworkPopularity.mbid, NetworkPopularity.source)
            .having(func.count() >= MOST_A_KEY)
        )
    }
    values: dict[tuple[str, str], int] = {}
    for source, said_ in ((KIND, given.items), (LISTENBRAINZ, given.listenbrainz)):
        for mbid, n in said_:
            if mbid not in want[source] or (mbid, source) in full:
                continue
            if bucket(mbid) == which and 0 < n <= MOST:
                values[mbid, source] = n
    # What it said in this bucket before is replaced by what it says now.
    in_bucket = func.get_byte(func.sha256(func.convert_to(NetworkPopularity.mbid, "UTF8")), 0)
    await db.execute(
        delete(NetworkPopularity).where(
            NetworkPopularity.server == server.key_id, in_bucket == which
        )
    )
    rows = [
        {"mbid": mbid, "server": server.key_id, "source": source, "value": n, "got_at": now}
        for (mbid, source), n in values.items()
    ]
    for start in range(0, len(rows), 2000):
        await db.execute(insert(NetworkPopularity).values(rows[start : start + 2000]))
    await db.flush()
    return len(rows)


# --- agreeing, and filling ---------------------------------------------------------------------


def middle(by_network: dict[str, list[int]]) -> int | None:
    """The number servers agree on, from what each network's servers say: the middle
    value, when the networks within MARGIN of it are AGREE or more (then the middle of
    theirs). None when they don't agree."""
    said_ = {net: statistics.median(values) for net, values in by_network.items() if values}
    if len(said_) < standing.AGREE:
        return None
    mid = statistics.median(said_.values())
    near = [v for v in said_.values() if mid / MARGIN <= v <= mid * MARGIN]
    if len(near) < standing.AGREE:
        return None
    return round(statistics.median(near))


async def agreed(
    db: AsyncSession, now: dt.datetime | None = None, source: str = KIND
) -> dict[str, int]:
    """Recording → the number by a source that servers with standing on unrelated networks
    agree on."""
    now = now or utcnow()
    servers = {
        s.key_id: s
        for s in await db.scalars(select(OpenServer).where(OpenServer.stopped_at.is_(None)))
        if standing.has_standing(s, now)
    }
    if len(servers) < standing.AGREE:
        return {}
    nets = await standing.unrelated(servers.values())
    by_mbid: dict[str, dict[str, list[int]]] = {}
    for mbid, server, value in await db.execute(
        select(NetworkPopularity.mbid, NetworkPopularity.server, NetworkPopularity.value).where(
            NetworkPopularity.server.in_(list(servers)), NetworkPopularity.source == source
        )
    ):
        net = nets.get(server)
        if net is not None:
            by_mbid.setdefault(mbid, {}).setdefault(net, []).append(value)
    out: dict[str, int] = {}
    for mbid, by_network in by_mbid.items():
        found = middle(by_network)
        if found is not None:
            out[mbid] = found
    return out


async def apply(db: AsyncSession, now: dt.datetime | None = None) -> int:
    """Give our tracks with no number of their own by a source what paired servers say
    (humpback.federation.friends_words), else the agreed one, and keep up those filled
    before; the albums' and artists' follow from their tracks. Returns how many numbers
    changed. The caller commits."""
    from humpback.federation import friends_words

    own = await own_library.find(db)
    if own is None:
        return 0
    network = (await said.switches(db))["take"] and await open_network.is_on(db)
    friends_say = await friends_words.by_friends(db)
    changed = 0
    for source in SOURCES:
        found: dict[str, tuple[int, str | None]] = {}
        if network:
            found = {m: (n, None) for m, n in (await agreed(db, now, source)).items()}
        prefix = f"{source}/"
        found |= {
            key.removeprefix(prefix): (value, by)
            for key, (value, by) in friends_say.items()
            if key.startswith(prefix)
        }
        if found:
            changed += await _fill(db, own, source, found)
    if changed:
        await recompute_popularity(db, own.id)
    await db.flush()
    return changed


async def _fill(
    db: AsyncSession, own: Library, source: str, found: dict[str, tuple[int, str | None]]
) -> int:
    """Put a source's numbers (recording → the number, and which paired server's it is) on the
    tracks with none of their own, marked as filled. Returns how many changed."""
    column = SOURCES[source][1]
    changes: list[dict[str, int]] = []
    marks: list[dict[str, Any]] = []
    for key, mbid, has in await db.execute(
        select(Track.item_key, Track.mbid, column).where(
            Track.library_id == own.id,
            Track.mbid.is_not(None),
            column.is_(None) | Track.item_key.in_(_filled(own, source)),
        )
    ):
        if str(mbid) not in found:
            continue
        value, by = found[str(mbid)]
        marks.append({"library_id": own.id, "item_key": key, "kind": source, "given_by": by})
        if has != value:
            changes.append({"key": key, "value": value})
    for start in range(0, len(marks), 5000):
        mark = insert(NetworkFilled).values(marks[start : start + 5000])
        await db.execute(
            mark.on_conflict_do_update(
                index_elements=["library_id", "item_key", "kind"],
                set_={"given_by": mark.excluded.given_by},
            )
        )
    if changes:
        conn = await db.connection()
        await conn.execute(
            update(Track.__table__)  # type: ignore[arg-type]
            .where(Track.library_id == own.id, Track.item_key == bindparam("key"))
            .values({column.key: bindparam("value")}),
            changes,
        )
    return len(changes)


async def tidy(db: AsyncSession) -> None:
    """Numbers for recordings this library no longer has a use for go. The caller commits."""
    own = await own_library.find(db)
    if own is None:
        return
    for source in SOURCES:
        await db.execute(
            delete(NetworkPopularity).where(
                NetworkPopularity.source == source,
                NetworkPopularity.mbid.not_in(wanted(own, source)),
            )
        )


async def filled(db: AsyncSession) -> int:
    """How many tracks here go by a number of the network's (for the card), or a paired
    server's."""
    own = await own_library.find(db)
    if own is None:
        return 0
    return (
        await db.scalar(
            select(func.count(func.distinct(NetworkFilled.item_key))).where(
                NetworkFilled.library_id == own.id, NetworkFilled.kind.in_(list(SOURCES))
            )
        )
        or 0
    )
