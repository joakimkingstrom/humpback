"""How sources rate albums, shared over the open network by agreement.

A server that looked an album's ratings up itself (humpback.album_ratings: CritiqueBrainz,
Discogs) says what it found, by the album's MusicBrainz ID and the source. One is used here
only where servers with standing on several unrelated networks (standing.AGREE) say about
the same: ratings move as people rate, and servers looked at different times, so "the same"
is within MARGIN (out of ten) of the middle value. The middle of those is used, so one
server can't pull it anywhere; the number of votes likewise.

It goes by the same two switches as texts (humpback.federation.texts: biographies and
reviews). An album taken this way isn't asked of the source until its rating would be due
again, which is the point: the sources are spared. A rating that came from the network is
marked (`album_ratings.network`) and never said on as this server's own; one this server
looks up itself later replaces it. One a paired server gave (humpback.federation.
friends_texts) comes first: what the network agrees on doesn't replace it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import random
import re
import statistics
from collections import Counter
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import about, own_library
from humpback.config import Settings
from humpback.db.models import Album, AlbumRating, NetworkAlbumRating, OpenServer, Peer
from humpback.db.models.base import utcnow
from humpback.federation import keys, open_network, signing, standing, texts
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/ratings"
KIND = "ratings"
MBID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SOURCES = (about.CRITIQUEBRAINZ, about.DISCOGS)
# A source's page, as it may be given: only these, so no server can send a listener anywhere.
PAGES = {
    about.CRITIQUEBRAINZ: re.compile(r"^https://critiquebrainz\.org/release-group/[0-9a-f-]{36}$"),
    about.DISCOGS: re.compile(r"^https://www\.discogs\.com/master/\d{1,12}$"),
}
LISTED = 5000  # ratings in an answer
MOST_A_KEY = 8  # servers whose rating for one album and source is kept
AGAIN_DAYS = 7  # before a bucket is asked of the same server again
MARGIN = 0.5  # how far from the middle value (out of ten) a rating may be and still agree
READ_AT_MOST = 2_000_000


def bucket(mbid: str) -> int:
    return hashlib.sha256(mbid.encode()).digest()[0]


def _wanted(own_id: int) -> Any:
    """The albums this library has a use for: those with a MusicBrainz ID."""
    return select(Album.mbid).where(Album.library_id == own_id, Album.mbid.is_not(None)).distinct()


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
    """A server of the open network asks for a bucket of the ratings this one looked up
    itself. BadSignature, Busy, Stopped, texts.NotGiven, or ValueError (not a bucket). The
    caller commits."""
    signer, told = open_network.asker(
        me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        asks = _Asks.model_validate(told)
    except ValidationError as exc:
        raise ValueError("not a bucket") from exc
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    if not (await texts.switches(db))["give"]:
        raise texts.NotGiven
    room, until = await open_network.left_today(db)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, 1, at, KIND) and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    in_bucket = func.get_byte(func.sha256(func.convert_to(AlbumRating.mbid, "UTF8")), 0)
    rows = await db.execute(
        select(
            AlbumRating.mbid,
            AlbumRating.source,
            AlbumRating.rating,
            AlbumRating.votes,
            AlbumRating.url,
        )
        .where(
            AlbumRating.rating.is_not(None),
            AlbumRating.network.is_(False),
            AlbumRating.source.in_(SOURCES),
            in_bucket == asks.bucket,
        )
        .order_by(AlbumRating.mbid, AlbumRating.source)
        .limit(LISTED)
    )
    out = {
        "items": [
            [mbid, source, round(float(rating or 0), 2), int(votes or 0), url]
            for mbid, source, rating, votes, url in rows
        ]
    }
    await open_network.spend(db, len(json.dumps(out)))
    return out


# --- asking -----------------------------------------------------------------------------------


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[tuple[str, str, float, int, str | None]] = Field(max_length=LISTED)


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> int:
    """After meeting a neighbour with standing here: ask it for one bucket of its ratings,
    and keep those for albums this library has. Returns how many were kept. The caller
    commits."""
    now = utcnow()
    if server.stopped_at is not None or not standing.has_standing(server, now):
        return 0
    if not (await texts.switches(db))["take"]:
        return 0
    if await db.scalar(select(Peer.id).where(Peer.key_id == server.key_id)) is not None:
        return 0
    own = await own_library.find(db)
    if own is None:
        return 0
    want = {str(m) for m in await db.scalars(_wanted(own.id)) if MBID.match(str(m))}
    if not want:
        return 0
    asked: dict[str, Any] = dict(server.asked or {})
    again = now - dt.timedelta(days=AGAIN_DAYS)

    def due(b: int) -> bool:
        had = asked.get(f"r{b}")
        try:
            return had is None or dt.datetime.fromisoformat(str(had)) < again
        except ValueError:
            return True

    counts = Counter(bucket(m) for m in want)
    open_ = [b for b in counts if due(b)]
    if not open_:
        return 0
    which = max(open_, key=lambda b: (counts[b], rng.random()))
    name = await keys.name(db, settings)
    body = json.dumps(
        {"name": name, "address": settings.app_url, "key": signing.b64(me.public), "bucket": which}
    ).encode()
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
    asked[f"r{which}"] = now.isoformat()
    server.asked = asked
    if got.status_code != 200 or len(got.content) > READ_AT_MOST:
        return 0
    try:
        given = _Given.model_validate_json(got.content)
    except ValidationError:
        return 0
    full = {
        (str(m), str(s))
        for m, s in await db.execute(
            select(NetworkAlbumRating.mbid, NetworkAlbumRating.source)
            .where(NetworkAlbumRating.server != server.key_id)
            .group_by(NetworkAlbumRating.mbid, NetworkAlbumRating.source)
            .having(func.count() >= MOST_A_KEY)
        )
    }
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for mbid, source, rating, votes, url in given.items:
        if (
            mbid in want
            and source in SOURCES
            and (mbid, source) not in full
            and bucket(mbid) == which
            and 0 < rating <= 10
            and 0 < votes <= 10**9
        ):
            page = url if url and PAGES[source].match(url) else None
            rows[(mbid, source)] = {
                "mbid": mbid, "source": source, "server": server.key_id,
                "rating": round(rating, 2), "votes": votes, "url": page, "got_at": now,
            }  # fmt: skip
    # What it said in this bucket before is replaced by what it says now.
    in_bucket = func.get_byte(func.sha256(func.convert_to(NetworkAlbumRating.mbid, "UTF8")), 0)
    await db.execute(
        delete(NetworkAlbumRating).where(
            NetworkAlbumRating.server == server.key_id, in_bucket == which
        )
    )
    values = list(rows.values())
    for start in range(0, len(values), 2000):
        await db.execute(insert(NetworkAlbumRating).values(values[start : start + 2000]))
    await db.flush()
    return len(values)


# --- agreeing, and filling ---------------------------------------------------------------------


def middle(by_network: dict[str, list[tuple[float, int, str | None]]]) -> Any:
    """The rating servers agree on, from what each network's servers say: (rating, votes,
    page) when AGREE networks or more are within MARGIN of the middle value, else None."""
    said_ = {
        net: (
            statistics.median(r for r, _, _ in values),
            statistics.median(v for _, v, _ in values),
            Counter(u for _, _, u in values).most_common(1)[0][0],
        )
        for net, values in by_network.items()
        if values
    }
    if len(said_) < standing.AGREE:
        return None
    mid = statistics.median(r for r, _, _ in said_.values())
    near = [one for one in said_.values() if abs(one[0] - mid) <= MARGIN]
    if len(near) < standing.AGREE:
        return None
    pages = Counter(u for _, _, u in near)
    page, times = pages.most_common(1)[0]
    return (
        round(statistics.median(r for r, _, _ in near), 2),
        round(statistics.median(v for _, v, _ in near)),
        page if times >= standing.AGREE else None,
    )


async def agreed(
    db: AsyncSession, now: dt.datetime | None = None
) -> dict[tuple[str, str], tuple[float, int, str | None]]:
    """(album, source) → the rating servers with standing on unrelated networks agree on."""
    now = now or utcnow()
    servers = {
        s.key_id: s
        for s in await db.scalars(select(OpenServer).where(OpenServer.stopped_at.is_(None)))
        if standing.has_standing(s, now)
    }
    if len(servers) < standing.AGREE:
        return {}
    nets = await standing.unrelated(servers.values())
    by_key: dict[tuple[str, str], dict[str, list[tuple[float, int, str | None]]]] = {}
    for mbid, source, server, rating, votes, url in await db.execute(
        select(
            NetworkAlbumRating.mbid,
            NetworkAlbumRating.source,
            NetworkAlbumRating.server,
            NetworkAlbumRating.rating,
            NetworkAlbumRating.votes,
            NetworkAlbumRating.url,
        ).where(NetworkAlbumRating.server.in_(list(servers)))
    ):
        net = nets.get(server)
        if net is not None:
            by_key.setdefault((mbid, source), {}).setdefault(net, []).append((rating, votes, url))
    out = {}
    for key, by_network in by_key.items():
        found = middle(by_network)
        if found is not None:
            out[key] = found
    return out


async def apply(db: AsyncSession, now: dt.datetime | None = None) -> int:
    """Give albums with no rating of their own from a source the agreed one, and keep up
    those filled before; one this server looked up itself is never replaced. Returns how
    many changed. The caller commits."""
    now = now or utcnow()
    if not (await texts.switches(db))["take"]:
        return 0
    found = await agreed(db, now)
    if not found:
        return 0
    _, off = await about.order(db)
    mine = {
        (r.mbid, r.source): r
        for r in await db.scalars(
            select(AlbumRating).where(AlbumRating.mbid.in_({m for m, _ in found}))
        )
    }
    changed = 0
    for (mbid, source), (rating, votes, url) in found.items():
        if source in off:
            continue
        had = mine.get((mbid, source))
        if had is not None and not had.network and had.rating is not None:
            continue  # (looked up here: this server's own word stands)
        if had is not None and had.given_by is not None:
            continue  # (a paired server's comes first)
        if (
            had is not None
            and had.network
            and (had.rating, had.votes, had.url) == (rating, votes, url)
        ):
            continue
        values = {"rating": rating, "votes": votes, "url": url, "checked_at": now,
                  "error": None, "network": True, "given_by": None}  # fmt: skip
        await db.execute(
            insert(AlbumRating)
            .values(mbid=mbid, source=source, **values)
            .on_conflict_do_update(index_elements=["mbid", "source"], set_=values)
        )
        changed += 1
    await db.flush()
    return changed


async def tidy(db: AsyncSession) -> None:
    """Ratings for albums this library no longer has go. The caller commits."""
    own = await own_library.find(db)
    if own is None:
        return
    await db.execute(
        delete(NetworkAlbumRating).where(NetworkAlbumRating.mbid.not_in(_wanted(own.id)))
    )


async def filled(db: AsyncSession) -> int:
    """How many ratings here are the network's (for the card)."""
    return (
        await db.scalar(
            select(func.count())
            .select_from(AlbumRating)
            .where(AlbumRating.network.is_(True), AlbumRating.given_by.is_(None))
        )
        or 0
    )
