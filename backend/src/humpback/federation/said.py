"""Similar artists, styles and moods, shared over the open network by agreement.

Some of what's known about music has no source that can be asked again: which artists
are like an artist, and the styles and moods of an artist or an album. Humpback has them
from Plex (humpback.own_import), so a library that never was in Plex has none.

Servers say what they have, and a name is **used only where several servers with standing
say it** (humpback.federation.standing.AGREE of them, on unrelated networks): one server's
word puts nothing anywhere. It's agreement, not truth: these are opinions, and it shows
that servers hold the same ones, which for "sounds like" and "melancholy" is what there is.

- **What's said**: for an artist's or an album's MusicBrainz ID, a list of names: its
  similar artists (`similar/<id>`), its styles (`styles/<id>`), its moods (`moods/<id>`).
- **Asking** (`take`, after a meeting, of a server with standing): one bucket (the first
  byte of the key's SHA-256) at a time, all the server says in it. Nothing in the request
  says what the asker holds. Kept are only the keys this library has a use for.
- **Agreeing and filling** (`apply`, hourly): a name counts when servers on AGREE
  unrelated networks say it. An artist or album here that has none of a kind gets what's
  agreed; it's kept up as that changes, and what Plex or a person put there is never
  touched.
- **Only a server's own word is given**: what was filled from the network isn't said on
  (`network_filled`), so an agreement can't feed itself.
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
from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    Album,
    Artist,
    ItemTag,
    Library,
    NetworkFilled,
    OpenServer,
    Peer,
    Said,
    SimilarArtist,
    Tag,
)
from humpback.db.models.base import utcnow
from humpback.federation import open_network, signing, standing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/said"
SIMILAR, STYLES, MOODS = "similar", "styles", "moods"
KINDS = (SIMILAR, STYLES, MOODS)
TAG_KIND = {STYLES: "style", MOODS: "mood"}
KEY = re.compile(
    r"^(similar|styles|moods)/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)
SETTINGS_KEY = "open_said"
PAGE = 1000  # keys in an answer
MOST_NAMES = 40  # names for one key
MOST_NAME = 120  # letters in a name
MOST_A_KEY = 8  # servers whose word about one key is kept
AGAIN_DAYS = 7  # before a bucket is asked of the same server again
READ_AT_MOST = 2_000_000


def bucket(key: str) -> int:
    return hashlib.sha256(key.encode()).digest()[0]


def fold(name: str) -> str:
    """A name as it's compared: case and spaces aside."""
    return " ".join(name.casefold().split())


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


# --- what this library has, and lacks ---------------------------------------------------------


async def _items(db: AsyncSession, own: Library) -> dict[int, tuple[str, bool]]:
    """Our own artists and albums with a MusicBrainz ID: key → (the ID, whether an artist)."""
    out: dict[int, tuple[str, bool]] = {}
    for model, artist in ((Artist, True), (Album, False)):
        for key, mbid in await db.execute(
            select(model.item_key, model.mbid).where(
                model.library_id == own.id,
                model.section_key == own_library.SECTION,
                model.mbid.is_not(None),
            )
        ):
            out[key] = (str(mbid), artist)
    return out


async def _held(db: AsyncSession, own: Library) -> dict[str, dict[int, list[str]]]:
    """What our items have of each kind: kind → {key: names, in order}."""
    out: dict[str, dict[int, list[str]]] = {kind: {} for kind in KINDS}
    for key, name in await db.execute(
        select(SimilarArtist.artist_item_key, SimilarArtist.name)
        .where(SimilarArtist.library_id == own.id)
        .order_by(SimilarArtist.artist_item_key, SimilarArtist.position)
    ):
        out[SIMILAR].setdefault(key, []).append(name)
    for key, kind, name in await db.execute(
        select(ItemTag.item_key, Tag.kind, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(ItemTag.library_id == own.id, Tag.kind.in_(("style", "mood")))
        .order_by(ItemTag.item_key, Tag.name)
    ):
        out[STYLES if kind == "style" else MOODS].setdefault(key, []).append(name)
    return out


async def _filled(db: AsyncSession, own: Library) -> set[tuple[int, str]]:
    return set(await _filled_by(db, own))


async def _filled_by(db: AsyncSession, own: Library) -> dict[tuple[int, str], str | None]:
    """What was filled from elsewhere, and by whom (None: the open network's agreement)."""
    return {
        (key, kind): by
        for key, kind, by in await db.execute(
            select(NetworkFilled.item_key, NetworkFilled.kind, NetworkFilled.given_by).where(
                NetworkFilled.library_id == own.id
            )
        )
    }


async def mine(db: AsyncSession, own: Library) -> dict[str, list[str]]:
    """This server's own word: what its artists and albums have that didn't come from the
    network, by key. (Two items with one ID: the longer list.)"""
    items, held, filled = await _items(db, own), await _held(db, own), await _filled(db, own)
    out: dict[str, list[str]] = {}
    for kind in KINDS:
        for key, names in held[kind].items():
            if key not in items or (key, kind) in filled:
                continue
            mbid, artist = items[key]
            if kind == SIMILAR and not artist:
                continue
            said = [name[:MOST_NAME] for name in names[:MOST_NAMES]]
            if len(said) > len(out.get(f"{kind}/{mbid}", [])):
                out[f"{kind}/{mbid}"] = said
    return out


async def wanted(db: AsyncSession, own: Library) -> dict[str, list[int]]:
    """The keys this library has a use for: its artists and albums that have none of a
    kind, or have what the network agreed on (kept up as that changes). key → our items."""
    items, held, filled = await _items(db, own), await _held(db, own), await _filled(db, own)
    out: dict[str, list[int]] = {}
    for key, (mbid, artist) in items.items():
        for kind in KINDS:
            if kind == SIMILAR and not artist:
                continue
            if key not in held[kind] or (key, kind) in filled:
                out.setdefault(f"{kind}/{mbid}", []).append(key)
    return out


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
    """A server of the open network asks for a bucket of what this one says. BadSignature,
    Busy, Stopped, NotGiven, or ValueError (not a bucket). The caller commits."""
    signer, said = await open_network.asker(
        db, me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        asks = _Asks.model_validate(said)
    except ValidationError as exc:
        raise ValueError("not a bucket") from exc
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    own = await own_library.find(db)
    if own is None or not (await switches(db))["give"]:
        raise NotGiven
    room, until = await open_network.left_for(db, row)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, 1, at, "said") and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    ours = await mine(db, own)
    items = [[key, ours[key]] for key in sorted(ours) if bucket(key) == asks.bucket][:PAGE]
    out = {"items": items}
    await open_network.spend(db, len(json.dumps(out)))
    return out


class NotGiven(Exception):
    """This server doesn't say what it has."""


# --- asking -----------------------------------------------------------------------------------


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[tuple[str, list[str]]] = Field(max_length=PAGE)


def _names(given: list[str]) -> list[str]:
    """A server's names for a key, read strictly: plain short texts, each once."""
    out: list[str] = []
    seen: set[str] = set()
    for name in given[:MOST_NAMES]:
        name = " ".join(str(name).split())[:MOST_NAME]
        if name and name.isprintable() and fold(name) not in seen:
            seen.add(fold(name))
            out.append(name)
    return out


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> int:
    """After meeting a neighbour with standing here: ask it for one bucket of what it says,
    and keep what this library has a use for. Returns how many keys were kept. The caller
    commits."""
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
    asked: dict[str, Any] = dict(server.asked or {})
    again = now - dt.timedelta(days=AGAIN_DAYS)

    def due(b: int) -> bool:
        had = asked.get(f"s{b}")
        try:
            return had is None or dt.datetime.fromisoformat(str(had)) < again
        except ValueError:
            return True

    counts: dict[int, int] = {}
    for key in want:
        counts[bucket(key)] = counts.get(bucket(key), 0) + 1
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
    asked[f"s{which}"] = now.isoformat()
    server.asked = asked
    if got.status_code != 200 or len(got.content) > READ_AT_MOST:
        return 0
    try:
        given = _Given.model_validate_json(got.content)
    except ValidationError:
        return 0
    kept = 0
    seen: set[str] = set()
    for key, names in given.items:
        if key not in want or key in seen or not KEY.match(key):
            continue
        seen.add(key)
        said = _names(names)
        if not said:
            continue
        had = await db.get(Said, (key, server.key_id))
        if had is not None:
            had.value, had.got_at = said, now
        else:
            others = await db.scalar(select(func.count()).select_from(Said).where(Said.key == key))
            if (others or 0) >= MOST_A_KEY:
                continue
            db.add(Said(key=key, server=server.key_id, value=said, got_at=now))
        kept += 1
    # What it no longer says in this bucket goes.
    for row in await db.scalars(select(Said).where(Said.server == server.key_id)):
        if bucket(row.key) == which and row.key not in seen:
            await db.delete(row)
    await db.flush()
    return kept


# --- agreeing, and filling ---------------------------------------------------------------------


def _spelling(ways: dict[str, int]) -> str:
    """The way most spell a name (the first in order of letters when it's a draw)."""
    return min(ways, key=lambda w: (-ways[w], w))


async def agreed(db: AsyncSession, now: dt.datetime | None = None) -> dict[str, list[str]]:
    """What servers with standing agree on: for each key, the names servers on AGREE
    unrelated networks say, those most say first (then by where they stand in the lists)."""
    now = now or utcnow()
    servers = {
        s.key_id: s
        for s in await db.scalars(select(OpenServer).where(OpenServer.stopped_at.is_(None)))
        if standing.has_standing(s, now)
    }
    if len(servers) < standing.AGREE:
        return {}
    nets: dict[str, str | None] = {}
    by_key: dict[str, list[Said]] = {}
    for row in await db.scalars(
        select(Said).where(Said.server.in_(list(servers))).order_by(Said.key, Said.server)
    ):
        by_key.setdefault(row.key, []).append(row)
    out: dict[str, list[str]] = {}
    for key, rows in by_key.items():
        if len(rows) < standing.AGREE:
            continue
        # name (folded) → the networks that say it, where it stands, and how it's spelt
        who: dict[str, set[str]] = {}
        place: dict[str, list[int]] = {}
        spelt: dict[str, dict[str, int]] = {}
        for row in rows:
            if row.server not in nets:
                nets.update(await standing.unrelated(servers.values()))
            net = nets[row.server]
            if net is None:
                continue
            for at, name in enumerate(row.value if isinstance(row.value, list) else []):
                if not isinstance(name, str):
                    continue
                who.setdefault(fold(name), set()).add(net)
                place.setdefault(fold(name), []).append(at)
                ways = spelt.setdefault(fold(name), {})
                ways[name] = ways.get(name, 0) + 1
        names = [n for n, by in who.items() if len(by) >= standing.AGREE]
        names.sort(key=lambda n: (-len(who[n]), sum(place[n]) / len(place[n]), n))
        if names:
            # spelt the way most servers spell it (whoever was asked first mustn't matter)
            out[key] = [_spelling(spelt[n]) for n in names]
    return out


async def apply(db: AsyncSession, now: dt.datetime | None = None) -> dict[str, int]:
    """Put what paired servers say (humpback.federation.friends_words), else what the open
    network agrees on, on the artists and albums here that have none of their own, and keep
    up those filled before. Returns how many items were changed, by kind. The caller
    commits."""
    from humpback.federation import friends_words

    out = dict.fromkeys(KINDS, 0)
    own = await own_library.find(db)
    if own is None:
        return out
    network = (await switches(db))["take"] and await open_network.is_on(db)
    found: dict[str, Any] = {
        key: (names, None) for key, names in (await agreed(db, now) if network else {}).items()
    }
    found |= await friends_words.by_friends(db)
    if not found:
        return out
    want = await wanted(db, own)
    held = await _held(db, own)
    filled = await _filled_by(db, own)
    tag_ids: dict[tuple[str, str], int] = {}

    async def tag(kind: str, name: str) -> int:
        if (kind, name) not in tag_ids:
            values = insert(Tag).values(library_id=own.id, kind=kind, name=name)
            tag_ids[(kind, name)] = (
                await db.execute(
                    values.on_conflict_do_update(
                        index_elements=["library_id", "kind", "name"],
                        set_={"name": values.excluded.name},
                    ).returning(Tag.id)
                )
            ).scalar_one()
        return tag_ids[(kind, name)]

    for key, items in want.items():
        kind = key.split("/")[0]
        if key not in found:
            continue  # (nothing agreed, now: what was filled stays as it is)
        names, by = found[key]
        for item in items:
            was = (item, kind) in filled
            has = held[kind].get(item, [])
            same = (
                has == names
                if kind == SIMILAR
                else sorted(fold(n) for n in has) == sorted(fold(n) for n in names)
            )
            if was and same:
                if filled[(item, kind)] != by:
                    await db.execute(
                        update(NetworkFilled)
                        .where(
                            NetworkFilled.library_id == own.id,
                            NetworkFilled.item_key == item,
                            NetworkFilled.kind == kind,
                        )
                        .values(given_by=by)
                    )
                continue  # (as it was filled: nothing more to do)
            if kind == SIMILAR:
                await db.execute(
                    delete(SimilarArtist).where(
                        SimilarArtist.library_id == own.id, SimilarArtist.artist_item_key == item
                    )
                )
                await db.execute(
                    insert(SimilarArtist).values(
                        [
                            {"library_id": own.id, "artist_item_key": item, "position": at,
                             "name": name[:255]}
                            for at, name in enumerate(names)
                        ]
                    )
                )  # fmt: skip
            else:
                kinds = select(Tag.id).where(Tag.library_id == own.id, Tag.kind == TAG_KIND[kind])
                await db.execute(
                    delete(ItemTag).where(
                        ItemTag.library_id == own.id,
                        ItemTag.item_key == item,
                        ItemTag.tag_id.in_(kinds),
                    )
                )
                ids = [await tag(TAG_KIND[kind], name[:255]) for name in names]
                await db.execute(
                    insert(ItemTag)
                    .values([{"library_id": own.id, "item_key": item, "tag_id": i} for i in ids])
                    .on_conflict_do_nothing()
                )
            mark = insert(NetworkFilled).values(
                library_id=own.id, item_key=item, kind=kind, given_by=by
            )
            await db.execute(
                mark.on_conflict_do_update(
                    index_elements=["library_id", "item_key", "kind"],
                    set_={"given_by": mark.excluded.given_by},
                )
            )
            out[kind] += 1
    await db.flush()
    return out


async def ours_now(db: AsyncSession, library_id: int, kind: str, items: list[int]) -> None:
    """These items got a kind from somewhere that isn't the network (Plex's, brought over):
    they're this server's own word from now on. The caller commits."""
    for start in range(0, len(items), 5000):
        await db.execute(
            delete(NetworkFilled).where(
                NetworkFilled.library_id == library_id,
                NetworkFilled.kind == kind,
                NetworkFilled.item_key.in_(items[start : start + 5000]),
            )
        )


async def tidy(db: AsyncSession) -> None:
    """What was said about keys this library no longer has a use for goes. The caller
    commits."""
    own = await own_library.find(db)
    if own is None:
        return
    want = set(await wanted(db, own))
    gone = [
        (key, server)
        for key, server in await db.execute(select(Said.key, Said.server))
        if key not in want
    ]
    for start in range(0, len(gone), 2000):
        await db.execute(
            delete(Said).where(tuple_(Said.key, Said.server).in_(gone[start : start + 2000]))
        )


# --- for the card -----------------------------------------------------------------------------


async def overview(db: AsyncSession) -> dict[str, Any]:
    own = await own_library.find(db)
    filled = dict.fromkeys(KINDS, 0)
    if own is not None:
        for kind, count in await db.execute(
            select(NetworkFilled.kind, func.count())
            .where(NetworkFilled.library_id == own.id)
            .group_by(NetworkFilled.kind)
        ):
            if kind in filled:
                filled[kind] = count
    return {
        **await switches(db),
        "said": (await db.scalar(select(func.count(func.distinct(Said.key)))) or 0),
        # (Artists and albums, each once: one may say similar artists, styles and moods.)
        "given": len({key.split("/", 1)[1] for key in await mine(db, own)})
        if own is not None
        else 0,
        "wanted": len(await wanted(db, own)) if own is not None else 0,
        "filled": {**filled, "popularity": await _popular(db)},
        "needed": standing.AGREE,
    }


async def _popular(db: AsyncSession) -> int:
    from humpback.federation import popularity  # (built on this)

    return await popularity.filled(db)
