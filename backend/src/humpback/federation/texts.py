"""What's written about artists and albums, shared over the open network.

A text (humpback.about: Wikipedia's lead section, Last.fm's biographies and album texts,
Discogs's artist profiles, CritiqueBrainz's album reviews) costs a server several requests
to sources that ask to be asked slowly. So servers pass on the ones they fetched
themselves, and a text is **shown only where several servers with standing give the very
same one** (humpback.federation.standing.AGREE of them, on unrelated networks): the same
page, the same revision, the same letters. One server's word puts nothing on a page.

- **What's listed**: for a key (`artist/<id>` or `album/<id>`, MusicBrainz IDs) and a
  source: the language, the page's revision, the text's length, and a SHA-256 of the
  page's address and the text. A list is small; the texts themselves are asked for apart.
- **Asking** (`take`, after a meeting, of a server with standing): one bucket (the first
  byte of the key's SHA-256) of its list at a time, which says nothing of what the asker
  holds. Then the texts that are agreed on and that this server lists, by key: that names
  them.
- **Agreeing** (`agreed`): the same revision and the same hash from servers on AGREE
  unrelated networks. Where servers with standing give different texts for one revision,
  somebody is wrong, and nothing is agreed for that key.
- **Checking** (`check`, hourly, a few): this server asks the source itself, if it asks
  that source at all (Last.fm needs a key). Where the page is still at that revision the
  text must be the same to the letter: then it counts for every server that listed it,
  and otherwise against them (the stopping rules). Discogs gives no revision, so its texts
  are never judged, only replaced. Either way the source's answer is this server's own
  from then on.
- **Only texts a server fetched itself are given**, never one it took from the network.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import random
import re
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, false, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import about, own_library
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import AboutText, Album, Artist, Library, NetworkText, OpenServer, Peer
from humpback.db.models.base import utcnow
from humpback.federation import keys, open_network, signing, standing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/texts"
KEY = re.compile(r"^(artist|album)/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")
# The sources whose texts are passed on, and where their pages are: only these, so no
# server can send a listener anywhere.
PAGES = {
    about.WIKIPEDIA: re.compile(r"^https://en\.wikipedia\.org/wiki/[^\s]{1,300}$"),
    about.LASTFM: re.compile(r"^https://www\.last\.fm/music/[^\s]{1,400}/\+wiki$"),
    about.DISCOGS: re.compile(r"^https://www\.discogs\.com/artist/\d{1,12}$"),
    about.CRITIQUEBRAINZ: re.compile(r"^https://critiquebrainz\.org/review/[0-9a-f-]{36}$"),
}
# Each source's licence; CritiqueBrainz's is the review's own, one of the Creative Commons.
LICENCES: dict[str, str | None] = {
    about.WIKIPEDIA: about.LICENCE,
    about.LASTFM: "CC BY-SA",
    about.DISCOGS: "CC0",
    about.CRITIQUEBRAINZ: None,
}
CC = re.compile(r"^CC BY(-NC)?(-SA|-ND)? \d\.\d$")
SETTINGS_KEY = "open_texts"
PAGE = 1000  # keys listed in an answer
TEXTS = 20  # texts in an answer
MOST_A_KEY = 8  # servers whose listing of one key is kept
AGAIN_DAYS = 7  # before a bucket is asked of the same server again
CHECKS = 3  # texts held up against the source in a run
READ_AT_MOST = 2_000_000
HEX = re.compile(r"^[0-9a-f]{64}$")
# A revision as the source gives it: Wikipedia's number, a date; empty where it gives none.
REVISION = re.compile(r"^[ -~]{0,40}$")


def licence(source: str, given: str | None) -> str | None:
    """The licence a text from another server is kept with: the source's, or for
    CritiqueBrainz the one given if it's a Creative Commons licence. None: not taken."""
    if source == about.CRITIQUEBRAINZ:
        return given if given and CC.match(given) else None
    return LICENCES.get(source)


def _newest(revision: str) -> tuple[int, str]:
    return (int(revision) if revision.isdigit() else 0, revision)


def bucket(key: str) -> int:
    return hashlib.sha256(key.encode()).digest()[0]


digest = about.digest


# --- the switches ---------------------------------------------------------------------------


async def switches(db: AsyncSession) -> dict[str, bool]:
    kept = await get_instance_value(db, SETTINGS_KEY)
    kept = kept if isinstance(kept, dict) else {}
    return {"give": kept.get("give") is not False, "take": kept.get("take") is not False}


async def set_switches(db: AsyncSession, give: bool | None, take: bool | None) -> dict[str, bool]:
    now = await switches(db)
    if give is not None:
        now["give"] = give
    if take is not None:
        now["take"] = take
    await put_instance_value(db, SETTINGS_KEY, now)
    return now


# --- what this library has a use for ----------------------------------------------------------


async def wanted(db: AsyncSession, own: Library) -> set[tuple[str, str]]:
    """The keys and sources this library has a use for: its artists and albums with a
    MusicBrainz ID and no text of their own, from each source not switched off here that
    this server hasn't asked about them itself."""
    _, off = await about.order(db)
    keys_: set[str] = set()
    for model, kind in ((Artist, "artist"), (Album, "album")):
        for (mbid,) in await db.execute(
            select(model.mbid).where(
                model.library_id == own.id,
                model.section_key == own_library.SECTION,
                model.mbid.is_not(None),
                func.coalesce(func.btrim(model.summary), "") == "",
            )
        ):
            if KEY.match(f"{kind}/{mbid}"):
                keys_.add(f"{kind}/{mbid}")
    out = {
        (key, source)
        for key in keys_
        for source in PAGES
        if source not in off and key.split("/")[0] in about.ABOUT[source]
    }
    asked = await db.execute(
        select(AboutText.key, AboutText.source).where(AboutText.network.is_(False))
    )
    return out - {(k, s) for k, s in asked}


def _ours() -> Any:
    """The texts this server gives: fetched by itself, from a source that's passed on."""
    return (
        AboutText.network.is_(False),
        AboutText.text.is_not(None),
        AboutText.sha256.is_not(None),
        AboutText.url.is_not(None),
        AboutText.source.in_(list(PAGES)),
    )


# --- giving -----------------------------------------------------------------------------------


class _Asks(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bucket: int | None = Field(default=None, ge=0, le=255)
    want: list[tuple[str, str]] | None = Field(default=None, max_length=TEXTS)


class NotGiven(Exception):
    """This server doesn't pass texts on."""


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
    """A server of the open network asks for a bucket of this one's list, or for texts by
    key. BadSignature, Busy, Stopped, NotGiven, or ValueError (neither). The caller commits."""
    signer, said = open_network.asker(
        me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        asks = _Asks.model_validate(said)
    except ValidationError as exc:
        raise ValueError("not a bucket") from exc
    if (asks.bucket is None) == (asks.want is None):
        raise ValueError("a bucket or texts, one of them")
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    if not (await switches(db))["give"]:
        raise NotGiven
    room, until = await open_network.left_today(db)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, 2, at, "texts") and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    out: dict[str, Any]
    if asks.bucket is not None:
        in_bucket = func.get_byte(func.sha256(func.convert_to(AboutText.key, "UTF8")), 0)
        rows = await db.execute(
            select(
                AboutText.key,
                AboutText.source,
                AboutText.language,
                func.coalesce(AboutText.revision, ""),
                AboutText.sha256,
                func.length(AboutText.text),
            )
            .where(*_ours(), in_bucket == asks.bucket)
            .order_by(AboutText.key, AboutText.source)
            .limit(PAGE)
        )
        out = {"items": [list(row) for row in rows]}
    else:
        pairs = [(key, source) for key, source in asks.want or []]
        found = await db.scalars(
            select(AboutText).where(
                *_ours(), tuple_(AboutText.key, AboutText.source).in_(pairs or [("", "")])
            )
        )
        out = {
            "texts": [[t.key, t.source, t.revision or "", t.url, t.text, t.licence] for t in found]
        }
    await open_network.spend(db, len(json.dumps(out)))
    return out


# --- asking -----------------------------------------------------------------------------------


class _Listed(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[tuple[str, str, str, str, str, int]] = Field(max_length=PAGE)


class _Texts(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # (key, source, revision, page, text, and the licence: older servers leave it out.)
    texts: list[
        tuple[str, str, str, str | None, str] | tuple[str, str, str, str | None, str, str | None]
    ] = Field(max_length=TEXTS)


async def _post(
    http: httpx.AsyncClient,
    settings: Settings,
    name: str,
    me: OurKey,
    server: OpenServer,
    asks: dict[str, Any],
) -> bytes | None:
    """One signed request; the answer's body, or None (busy, refused, unreachable)."""
    body = json.dumps(
        {"name": name, "address": settings.app_url, "key": signing.b64(me.public), **asks}
    ).encode()
    headers = signing.sign(me.private, me.id, method="POST", path=PATH, body=body, to=server.key_id)
    try:
        got = await http.post(
            f"{server.address}{PATH}",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        return None
    if got.status_code != 200 or len(got.content) > READ_AT_MOST:
        return b"" if got.status_code not in (429, 503) else None
    return got.content


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> int:
    """After meeting a neighbour with standing here: ask it for one bucket of its list,
    then for the texts that are agreed on and that it lists. Returns how many texts were
    put in. The caller commits."""
    now = utcnow()
    if server.stopped_at is not None or not standing.has_standing(server, now):
        return 0
    if not (await switches(db))["take"]:
        return 0
    if await db.scalar(select(Peer.id).where(Peer.key_id == server.key_id)) is not None:
        return 0
    own = await own_library.find(db)
    if own is None:
        return 0
    want = await wanted(db, own)
    if not want:
        return 0
    name = await keys.name(db, settings)
    asked: dict[str, Any] = dict(server.asked or {})
    again = now - dt.timedelta(days=AGAIN_DAYS)

    def due(b: int) -> bool:
        had = asked.get(f"t{b}")
        try:
            return had is None or dt.datetime.fromisoformat(str(had)) < again
        except ValueError:
            return True

    counts: dict[int, int] = {}
    for key, _ in want:
        counts[bucket(key)] = counts.get(bucket(key), 0) + 1
    open_ = [b for b in counts if due(b)]
    if open_:
        which = max(open_, key=lambda b: (counts[b], rng.random()))
        got = await _post(http, settings, name, me, server, {"bucket": which})
        if got is None:
            return 0  # (busy: asked again at a later meeting)
        asked[f"t{which}"] = now.isoformat()
        server.asked = asked
        await _list(db, server, which, got, want, now)
    return await _fetch(db, http, settings, name, me, server, want, now)


async def _list(
    db: AsyncSession,
    server: OpenServer,
    which: int,
    got: bytes,
    want: set[tuple[str, str]],
    now: dt.datetime,
) -> None:
    """Keep what a server lists in a bucket, for the keys this library has a use for."""
    try:
        listed = _Listed.model_validate_json(got).items if got else []
    except ValidationError:
        listed = []
    seen: set[tuple[str, str]] = set()
    for key, source, language, revision, sha, length in listed:
        if (
            (key, source) not in want
            or (key, source) in seen
            or source not in PAGES
            or bucket(key) != which
            or not HEX.match(sha)
            or not REVISION.match(revision)
            or not 0 < length <= about.MOST
            or not 0 < len(language) <= 12
        ):
            continue
        seen.add((key, source))
        values = {"language": language, "revision": revision, "sha256": sha, "length": length}
        had = await db.get(NetworkText, (key, source, server.key_id))
        if had is not None:
            if (had.revision, had.sha256) != (revision, sha):
                had.got_at = now
            had.language, had.revision, had.sha256, had.length = language, revision, sha, length
            continue
        others = await db.scalar(
            select(func.count())
            .select_from(NetworkText)
            .where(NetworkText.key == key, NetworkText.source == source)
        )
        if (others or 0) < MOST_A_KEY:
            db.add(NetworkText(key=key, source=source, server=server.key_id, got_at=now, **values))
    # What it no longer lists in this bucket goes.
    for row in await db.scalars(select(NetworkText).where(NetworkText.server == server.key_id)):
        if bucket(row.key) == which and (row.key, row.source) not in seen:
            await db.delete(row)
    await db.flush()


async def agreed(db: AsyncSession, now: dt.datetime | None = None) -> dict[tuple[str, str], Any]:
    """What servers with standing agree on: (key, source) → (revision, hash, language, the
    servers that list it). The same revision and hash from AGREE unrelated networks; the
    newest revision when several are; nothing where a revision has two texts. A source
    that gives no revision (Discogs): the text most networks give."""
    now = now or utcnow()
    servers = {
        s.key_id: s
        for s in await db.scalars(select(OpenServer).where(OpenServer.stopped_at.is_(None)))
        if standing.has_standing(s, now)
    }
    if len(servers) < standing.AGREE:
        return {}
    nets: dict[str, str | None] = {}
    by_key: dict[tuple[str, str], list[NetworkText]] = {}
    for row in await db.scalars(
        select(NetworkText)
        .where(NetworkText.server.in_(list(servers)))
        .order_by(NetworkText.key, NetworkText.source, NetworkText.server)
    ):
        by_key.setdefault((row.key, row.source), []).append(row)
    out: dict[tuple[str, str], Any] = {}
    for pair, rows in by_key.items():
        if len(rows) < standing.AGREE:
            continue
        hashes: dict[str, set[str]] = {}  # revision → the hashes given for it
        who: dict[tuple[str, str], list[NetworkText]] = {}
        for row in rows:
            hashes.setdefault(row.revision, set()).add(row.sha256)
            who.setdefault((row.revision, row.sha256), []).append(row)
        if any(len(given) > 1 for revision, given in hashes.items() if revision):
            continue  # one revision, two texts: somebody is wrong
        best: tuple[tuple[int, str, int], str, str] | None = None
        for (revision, sha), backers in who.items():
            networks: set[str] = set()
            for row in backers:
                if row.server not in nets:
                    nets.update(await standing.unrelated(servers.values()))
                net = nets[row.server]
                if net is not None:
                    networks.add(net)
            # (The newest revision; where there is none, the text most networks give.)
            rank = (*_newest(revision), len(networks))
            if len(networks) >= standing.AGREE and (best is None or rank > best[0]):
                best = (rank, revision, sha)
        if best is not None:
            backers = who[(best[1], best[2])]
            out[pair] = (best[1], best[2], backers[0].language, [r.server for r in backers])
    return out


async def _fetch(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    name: str,
    me: OurKey,
    server: OpenServer,
    want: set[tuple[str, str]],
    now: dt.datetime,
) -> int:
    """Ask a server for the agreed texts it lists and this server doesn't hold yet."""
    found = await agreed(db, now)
    due: dict[tuple[str, str], tuple[str, str, str]] = {}
    for pair, (revision, sha, language, backers) in found.items():
        if pair not in want or server.key_id not in backers:
            continue
        held = await db.get(AboutText, pair)
        if held is not None and (not held.network or held.sha256 == sha or held.given_by):
            continue  # (its own, the same, or a paired server's: that comes first)
        due[pair] = (revision, sha, language)
        if len(due) >= TEXTS:
            break
    if not due:
        return 0
    got = await _post(http, settings, name, me, server, {"want": [list(pair) for pair in due]})
    try:
        texts = _Texts.model_validate_json(got).texts if got else []
    except ValidationError:
        return 0
    put = 0
    for key, source, revision, url, text, *more in texts:
        wanted_ = due.pop((key, source), None)
        if wanted_ is None or revision != wanted_[0] or digest(url, text) != wanted_[1]:
            continue  # (not what was agreed on)
        if not url or not PAGES[source].match(url) or not 0 < len(text) <= about.MOST:
            continue
        kept = licence(source, more[0] if more else None)
        if kept is None:
            continue  # (no licence it can be shown under)
        values = {
            "text": text,
            "url": url,
            "revision": revision or None,
            "sha256": wanted_[1],
            "language": wanted_[2],
            "licence": kept,
            "network": True,
            "given_by": None,
            "checked_at": now,
            "error": None,
        }
        await db.execute(
            insert(AboutText)
            .values(key=key, source=source, **values)
            .on_conflict_do_update(index_elements=[AboutText.key, AboutText.source], set_=values)
        )
        put += 1
    await db.flush()
    return put


# --- checking ---------------------------------------------------------------------------------


async def check(
    db: AsyncSession, http: httpx.AsyncClient, *, paired: bool = False
) -> tuple[int, list[str]]:
    """Hold a few texts from the network up against the source: this server asks it
    itself (`paired`: texts paired servers gave, humpback.federation.friends_texts). Where
    the page is still at the revision listed or given, the text has to be the same; then
    it counts for the servers that listed it and the paired server that gave it, otherwise
    against them. Returns how many were judged and the servers stopped. Commits as it
    goes."""
    from humpback.federation import friends_texts

    judged, stopped = 0, []
    # Only from sources this server asks itself: the others stay as they came.
    asks = {kind: await about.asked(db, kind) for kind in ("artist", "album")}
    rows = list(
        await db.scalars(
            select(AboutText)
            .where(
                AboutText.network.is_(True),
                AboutText.given_by.is_not(None) if paired else AboutText.given_by.is_(None),
                or_(
                    *(
                        AboutText.key.startswith(f"{kind}/") & AboutText.source.in_(sources)
                        for kind, sources in asks.items()
                        if sources
                    ),
                    false(),
                ),
            )
            .order_by(AboutText.checked_at)
            .limit(CHECKS)
        )
    )
    for held in rows:
        match = KEY.match(held.key)
        if match is None:
            continue
        key, source, revision = held.key, held.source, held.revision
        given_by, given = held.given_by, held.sha256
        kind: about.Kind = "album" if match.group(1) == "album" else "artist"
        ours = await about.look_up(db, http, kind, match.group(2), source)  # (commits)
        if ours.error or ours.network:
            continue  # (the source couldn't be asked: another time)
        now = utcnow()
        listings = list(
            await db.scalars(
                select(NetworkText).where(NetworkText.key == key, NetworkText.source == source)
            )
        )
        if ours.revision and ours.revision == revision:
            judged += 1
            for listing in listings:
                if listing.revision != revision:
                    continue
                server = await db.get(OpenServer, listing.server)
                if server is None or server.stopped_at is not None:
                    continue
                server.checked += 1
                if listing.sha256 == ours.sha256:
                    if server.ok_since is None:
                        server.ok_since = now
                    continue
                evidence = {"key": f"{source}:{key}", "said": listing.sha256, "found": ours.sha256}
                if await standing.found_wrong(db, server, evidence, now):
                    stopped.append(server.name)
            if given_by is not None:
                who = await friends_texts.judge(
                    db, given_by, f"{source}:{key}", given, ours.sha256, now
                )
                if who is not None:
                    stopped.append(who)
        # (The source's own answer is here now: what others list of it isn't needed.)
        await db.execute(
            delete(NetworkText).where(NetworkText.key == key, NetworkText.source == source)
        )
        await db.commit()
    return judged, stopped


async def tidy(db: AsyncSession) -> None:
    """Listings of keys this library no longer has a use for go. The caller commits."""
    own = await own_library.find(db)
    want = await wanted(db, own) if own is not None else set()
    gone = sorted(
        (key, source)
        for key, source in await db.execute(select(NetworkText.key, NetworkText.source).distinct())
        if (key, source) not in want
    )
    for start in range(0, len(gone), 5000):
        await db.execute(
            delete(NetworkText).where(
                tuple_(NetworkText.key, NetworkText.source).in_(gone[start : start + 5000])
            )
        )


# --- for the card -----------------------------------------------------------------------------


async def overview(db: AsyncSession) -> dict[str, Any]:
    own = await own_library.find(db)
    count = select(func.count()).select_from(AboutText)
    listed = select(func.count()).select_from(
        select(NetworkText.key, NetworkText.source).distinct().subquery()
    )
    return {
        **await switches(db),
        "listed": await db.scalar(listed) or 0,
        "given": await db.scalar(count.where(*_ours())) or 0,
        "wanted": len(await wanted(db, own)) if own is not None else 0,
        "taken": await db.scalar(
            count.where(
                AboutText.network.is_(True),
                AboutText.given_by.is_(None),
                AboutText.text.is_not(None),
            )
        )
        or 0,
        "needed": standing.AGREE,
    }
