"""What sources have written about artists and albums, and how they rate albums, between
paired servers: the texts a server fetched itself (humpback.about: Wikipedia's lead
section, Last.fm's biographies and album texts, Discogs's artist profiles, CritiqueBrainz's
reviews) and the ratings it looked up itself (humpback.album_ratings). On the open network
a text is taken only where several servers give the very same one
(humpback.federation.texts); between paired servers it's one server's word, taken because
an admin chose to, and held up against the source as the network's texts are.

- **Giving** (to each paired server, until an admin turns it off for that one): a summary
  of the keys this server has something for (`wikipedia:artist/<id>`,
  `critiquebrainz:album/<id>`, `discogs:rating/<album id>`: the source, then what it's
  about), and, asked for some of them, a pack of them, signed (`SIGNS`). Only what it
  fetched or looked up itself, never what the network or another paired server gave.
- **Taking** (off until an admin turns it on for a paired server): every hour, what this
  library has a use for that the summary may hold: texts where the open network's would
  be taken (texts.wanted), ratings of its albums where none was looked up here. Put in as
  it came, marked with who gave it (`given_by`), and asked of the source here when it's
  due, as what the network gave is.
- **First**: what a paired server gave comes before what the open network agrees on,
  which doesn't replace it, and it isn't asked of other paired servers.
- **Checking** (texts.check with `friends`): a few texts an hour are held up against the
  source. Where the page is still at the revision given, the text has to be the same to
  the letter; when too many aren't, nothing more is taken from that server and what it
  gave is taken out. Ratings move as people rate, so they aren't judged: the source's own
  replaces them once it's asked.
- **Taken out** when taking is turned off or the pairing ends (`forget`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import about, own_library
from humpback.db.models import AboutText, AlbumRating, Library, Peer, PeerExchange
from humpback.db.models.base import utcnow
from humpback.federation import album_ratings, friends, metadata, texts
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

SIGNS = b"humpback-texts:"  # what a pack's signature is over, before the pack
SUMMARY_PATH = "/federation/texts/summary"
PACK_PATH = "/federation/texts"
RATING = "rating"
KEY = re.compile(
    r"^([a-z]{1,24}):(artist|album|rating)/"
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)
PAGE = 50  # keys to a pack: a text is up to about.MOST letters
PAGES = 40  # packs asked of one paired server an hour
AGAIN_DAYS = 7  # before what a summary may hold is asked for again


class NotGiven(Exception):
    """This server gives that one nothing of this (an admin turned it off)."""


def bucket(key: str) -> int:
    return hashlib.sha256(key.encode()).digest()[0]


def parse(key: str) -> tuple[str, str, str] | None:
    """A key's source, what it's about ("artist", "album", or "rating": an album's) and
    the MusicBrainz ID. None: not a key of this kind."""
    match = KEY.match(key)
    if match is None:
        return None
    source, what, mbid = match.groups()
    if what == RATING:
        return (source, what, mbid) if source in album_ratings.SOURCES else None
    if source not in texts.PAGES or what not in about.ABOUT.get(source, ()):
        return None
    return source, what, mbid


# --- what this server has, and wants ----------------------------------------------------------


async def mine(db: AsyncSession) -> dict[str, str]:
    """What this server fetched or looked up itself, by key, with what changes when that
    does: a text's hash; a rating, how many rated it and the page."""
    out: dict[str, str] = {}
    for key, source, sha in await db.execute(
        select(AboutText.key, AboutText.source, AboutText.sha256).where(*texts._ours())
    ):
        if parse(f"{source}:{key}") is not None:
            out[f"{source}:{key}"] = str(sha)
    for mbid, source, rating, votes, url in await db.execute(
        select(
            AlbumRating.mbid,
            AlbumRating.source,
            AlbumRating.rating,
            AlbumRating.votes,
            AlbumRating.url,
        ).where(
            AlbumRating.network.is_(False),
            AlbumRating.rating.is_not(None),
            AlbumRating.source.in_(album_ratings.SOURCES),
        )
    ):
        if parse(f"{source}:{RATING}/{mbid}") is not None:
            out[f"{source}:{RATING}/{mbid}"] = f"{round(rating or 0, 2)} {votes or 0} {url or ''}"
    return out


async def wanted(db: AsyncSession, own: Library) -> set[str]:
    """The keys this library has a use for: texts as the open network's would be taken
    (texts.wanted: no text of its own, never asked of that source here), and ratings of
    its albums from the sources that are on, where none was found here. Not what a paired
    server gave already."""
    out = {f"{source}:{key}" for key, source in await texts.wanted(db, own)}
    _, off = await about.order(db)
    sources = [source for source in album_ratings.SOURCES if source not in off]
    for mbid in await db.scalars(album_ratings._wanted(own.id)):
        if album_ratings.MBID.match(str(mbid)):
            out.update(f"{source}:{RATING}/{mbid}" for source in sources)
    for mbid, source in await db.execute(
        select(AlbumRating.mbid, AlbumRating.source).where(
            AlbumRating.network.is_(False), AlbumRating.rating.is_not(None)
        )
    ):
        out.discard(f"{source}:{RATING}/{mbid}")  # (looked up here)
    for mbid, source in await db.execute(
        select(AlbumRating.mbid, AlbumRating.source).where(AlbumRating.given_by.is_not(None))
    ):
        out.discard(f"{source}:{RATING}/{mbid}")
    for key, source in await db.execute(
        select(AboutText.key, AboutText.source).where(AboutText.given_by.is_not(None))
    ):
        out.discard(f"{source}:{key}")
    return out


# --- giving -----------------------------------------------------------------------------------


async def _given(db: AsyncSession, asker: Peer) -> dict[str, str]:
    if not await friends.gives(db, asker.id, friends.TEXTS):
        return {}
    return await mine(db)


async def summary(db: AsyncSession, asker: Peer, known: str | None) -> dict[str, Any]:
    """This server's summary for a paired server: the keys it has a text or a rating of its
    own for (`known`: the version the asker has already, when nothing has changed since).
    Empty when giving to that server is off."""
    return friends.keys_summary(await _given(db, asker), known)


class _Keys(BaseModel):
    model_config = ConfigDict(extra="ignore")
    keys: list[Annotated[str, StringConstraints(max_length=120)]] = Field(max_length=PAGE)


async def pack(db: AsyncSession, me: OurKey, asker: Peer, body: bytes) -> dict[str, Any]:
    """A signed pack of the texts and ratings a paired server asked for (those this server
    fetched or looked up itself). ValueError: not such a request; NotGiven: giving to that
    server is off."""
    try:
        asked = _Keys.model_validate_json(body)
    except ValidationError as exc:
        raise ValueError("not a list of keys") from exc
    if not await friends.gives(db, asker.id, friends.TEXTS):
        raise NotGiven
    order = list(dict.fromkeys(asked.keys))
    written: list[tuple[str, str]] = []
    rated: list[tuple[str, str]] = []
    for key in order:
        if (found := parse(key)) is None:
            continue
        source, what, mbid = found
        if what == RATING:
            rated.append((mbid, source))
        else:
            written.append((f"{what}/{mbid}", source))
    items: dict[str, Any] = {}
    if written:
        for row in await db.scalars(
            select(AboutText).where(
                *texts._ours(), tuple_(AboutText.key, AboutText.source).in_(written)
            )
        ):
            items[f"{row.source}:{row.key}"] = {
                "revision": row.revision or "",
                "page": row.url,
                "text": row.text,
                "licence": row.licence,
                "language": row.language,
            }
    if rated:
        for rating in await db.scalars(
            select(AlbumRating).where(
                AlbumRating.network.is_(False),
                AlbumRating.rating.is_not(None),
                tuple_(AlbumRating.mbid, AlbumRating.source).in_(rated),
            )
        ):
            items[f"{rating.source}:{RATING}/{rating.mbid}"] = {
                "rating": round(rating.rating or 0, 2),
                "votes": rating.votes or 0,
                "page": rating.url,
            }
    return friends.signed_pack(me, SIGNS, [[key, items[key]] for key in order if key in items])


# --- taking -----------------------------------------------------------------------------------


class _PackIn(friends.PackIn):
    items: list[tuple[str, Any]] = Field(max_length=PAGE)


class _Text(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    revision: str = Field(default="", max_length=40)
    page: str = Field(max_length=500)
    text: str = Field(min_length=1, max_length=about.MOST)
    licence: str | None = Field(default=None, max_length=40)
    language: str = Field(default=about.LANGUAGE, min_length=1, max_length=12)


class _Rating(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    rating: float = Field(gt=0, le=10)
    votes: int = Field(gt=0, le=10**9)
    page: str | None = Field(default=None, max_length=500)


def _open_to(held: AboutText | AlbumRating | None) -> bool:
    """Whether what's held may give way to what a paired server gives: nothing yet, or what
    the open network agreed on."""
    return held is None or (held.network and held.given_by is None)


async def _keep_text(
    db: AsyncSession, by: str, source: str, key: str, given: _Text, now: dt.datetime
) -> bool:
    if not texts.PAGES[source].match(given.page) or not texts.REVISION.match(given.revision):
        return False
    licence = texts.licence(source, given.licence)
    if licence is None:
        return False  # (no licence it can be shown under)
    held = await db.get(AboutText, (key, source), populate_existing=True)
    if not _open_to(held):
        return False  # (asked of the source here, or another paired server's)
    values = {
        "text": given.text,
        "url": given.page,
        "revision": given.revision or None,
        "sha256": about.digest(given.page, given.text),
        "language": given.language,
        "licence": licence,
        "network": True,
        "given_by": by,
        "checked_at": now,
        "error": None,
    }
    await db.execute(
        insert(AboutText)
        .values(key=key, source=source, **values)
        .on_conflict_do_update(index_elements=[AboutText.key, AboutText.source], set_=values)
    )
    return True


async def _keep_rating(
    db: AsyncSession, by: str, source: str, mbid: str, given: _Rating, now: dt.datetime
) -> bool:
    held = await db.get(AlbumRating, (mbid, source), populate_existing=True)
    if not _open_to(held) and not (held is not None and not held.network and held.rating is None):
        return False  # (looked up here and found, or another paired server's)
    page = given.page if given.page and album_ratings.PAGES[source].match(given.page) else None
    values = {
        "rating": round(given.rating, 2),
        "votes": given.votes,
        "url": page,
        "checked_at": now,
        "error": None,
        "network": True,
        "given_by": by,
    }
    await db.execute(
        insert(AlbumRating)
        .values(mbid=mbid, source=source, **values)
        .on_conflict_do_update(index_elements=["mbid", "source"], set_=values)
    )
    return True


async def _keep(db: AsyncSession, peer_id: int, asked: list[str], given: _PackIn) -> int:
    """Put in what a pack gives of the keys asked for, where nothing better is held. How
    many were put in."""
    now = utcnow()
    by = friends.giver(peer_id)
    wanted_here = set(asked)
    seen: set[str] = set()
    kept = 0
    for key, value in given.items:
        if key not in wanted_here or key in seen or (found := parse(key)) is None:
            continue
        seen.add(key)
        source, what, mbid = found
        try:
            if what == RATING:
                put = await _keep_rating(db, by, source, mbid, _Rating.model_validate(value), now)
            else:
                text = _Text.model_validate(value)
                put = await _keep_text(db, by, source, f"{what}/{mbid}", text, now)
        except ValidationError:
            continue
        kept += put
    await db.flush()
    return kept


async def take(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> int:
    """Ask a paired server for the texts and ratings this library has a use for, those its
    summary may hold. Returns how many were put in. A problem is kept on the pairing's
    state. Commits."""
    row = await friends.state(db, peer.id, friends.TEXTS)
    own = await own_library.find(db)
    if not row.take or row.stopped_at is not None or own is None:
        return 0
    peer_id, name = peer.id, peer.name
    kept = 0
    try:
        changed = await friends.fetch_summary(http, me, peer, row, SUMMARY_PATH)
        bits, hashes = row.summary, row.summary_hashes
        if not bits:
            row.problem = None
            row.to_ask, row.looked_at = 0, utcnow()
            await db.commit()
            return 0
        now = utcnow()
        again = now - dt.timedelta(days=AGAIN_DAYS)
        asked: dict[str, Any] = {} if changed else dict(row.asked or {})
        maybe = sorted(
            (bucket(key), key)
            for key in await wanted(db, own)
            if metadata.may_hold(bits, hashes, key)
        )
        maybe = [(b, key) for b, key in maybe if friends.due(asked, f"t{b}", again)]
        sent = 0
        for start in range(0, min(len(maybe), PAGES * PAGE), PAGE):
            part = [key for _, key in maybe[start : start + PAGE]]
            answer = await metadata._ask(
                http, me, peer, PACK_PATH, body=json.dumps({"keys": part}).encode()
            )
            given = friends.read_pack(peer, answer, SIGNS, _PackIn)
            kept += await _keep(db, peer_id, part, given)
            sent = start + len(part)
            await db.commit()
        left = {b for b, _ in maybe[sent:]}
        for b in {b for b, _ in maybe[:sent]} - left:
            asked[f"t{b}"] = now.isoformat()
        row = await friends.state(db, peer_id, friends.TEXTS)
        row.asked = asked
        if kept:
            row.taken += kept
            row.taken_at = utcnow()
        row.problem = None
        row.to_ask, row.looked_at = len(maybe) - sent, utcnow()
    except PairingError as exc:
        await db.rollback()
        row = await friends.state(db, peer_id, friends.TEXTS)
        row.problem = str(exc)
        log.info("Texts and ratings from %s: %s", name, exc)
    await db.commit()
    return kept


# --- checking, and taking it out ------------------------------------------------------------------


async def judge(
    db: AsyncSession,
    given_by: str,
    key: str,
    said: str | None,
    found: str | None,
    now: dt.datetime,
) -> str | None:
    """A text a paired server gave, held up against what the source has at the same
    revision (texts.check): it counts for that server, or against it. Returns its name
    when that stopped taking from it; what it gave is then taken out. The caller commits."""
    peer_id = friends.peer_of(given_by)
    if peer_id is None:
        return None
    row = await db.get(PeerExchange, (peer_id, friends.TEXTS))
    if row is None or row.stopped_at is not None:
        return None
    row.checked += 1
    if said == found:
        return None
    if not friends.found_wrong(row, {"key": key, "said": said, "found": found}, now):
        return None
    await forget(db, peer_id)
    peer = await db.get(Peer, peer_id)
    name = peer.name if peer is not None else given_by
    log.warning("Texts and ratings from %s stopped: %s", name, row.problem)
    return name


async def held(db: AsyncSession, peer_id: int) -> int:
    """How many texts and ratings here a paired server gave."""
    by = friends.giver(peer_id)
    written = await db.scalar(
        select(func.count()).select_from(AboutText).where(AboutText.given_by == by)
    )
    rated = await db.scalar(
        select(func.count()).select_from(AlbumRating).where(AlbumRating.given_by == by)
    )
    return int(written or 0) + int(rated or 0)


async def forget(db: AsyncSession, peer_id: int) -> int:
    """Take out the texts and ratings a paired server gave: those artists and albums have
    none from that source until the source is asked here, or something else gives one.
    Returns how many went. The caller commits."""
    gone = await held(db, peer_id)
    by = friends.giver(peer_id)
    await db.execute(delete(AboutText).where(AboutText.given_by == by))
    await db.execute(delete(AlbumRating).where(AlbumRating.given_by == by))
    # (What other paired servers have of them is asked for again at the next run.)
    await db.execute(
        update(PeerExchange)
        .where(PeerExchange.kind == friends.TEXTS, PeerExchange.peer_id != peer_id)
        .values(asked={})
    )
    await db.flush()
    return gone
