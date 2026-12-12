"""The open network: servers that find each other without their admins pairing them.

Off until an admin turns it on. A server that takes part says so in what it publishes of
itself (`supports` has "open"), and other servers of the network may then learn its address
from one another. That's all this is so far: **who is there**. No library is ever shared
this way, and nothing a server of the open network says is believed; what they may give
each other (metadata, checked and with trust that has to be earned) builds on it.

**Meeting.** Every few minutes (a round: humpback.federation.rounds) a server asks two of
its neighbours to compare notes: `POST /federation/open/meet`, signed with its key, which
it sends along. A key's id is made from the key, so the request proves which server asks
without the two having met. The answer names a few of the answering server's own
neighbours, by address and key id.

**Who a server keeps.** About eight neighbours. It learns of servers only from the ones it
chose to ask, and makes a neighbour of one only after finding it at the address given, with
the key named, saying it takes part. It never keeps anything of a server that merely asked
it. One that stops answering is left for longer each time, then let go.

**Looking after itself.** A set number of exchanges answered a round, half kept for its own
neighbours; "busy, try later" to the rest. Addresses learnt from others are only ever
fetched over https, on the public internet, with no redirects followed: another server
can't point this one at the home network.

**Getting in.** An admin gives the address of one server that takes part; a paired server
that takes part counts too. (A published list to start from comes later.)

**What they may give each other** is answers from the source, believed only as far as the
giving server has earned: humpback.federation.standing.

**Records passed on.** After a meeting the asking server also asks for signed records: the
other server's own (its figures, its library's shape, the gigs its people share) and those
it holds of servers with standing: humpback.federation.records.

**Stopping.** Turning it off keeps the servers learnt of, for when it's turned on again
(they're tried afresh then); nothing is asked of them and nothing answered meanwhile.
Forgetting them is the admin's own choice (`forget`).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import random
import re
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__
from humpback.artwork import fetch
from humpback.config import Settings, get_settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import OpenServer, Peer
from humpback.db.models.base import utcnow
from humpback.federation import keys, pairing, rounds, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError
from humpback.federation.signing import BadSignature

log = logging.getLogger(__name__)

ON_KEY = "open_network"
OPEN = "open"  # in a server's `supports` when it takes part
MEET = "/federation/open/meet"
MOST_KNOWN = 500  # servers remembered; the neighbours are a few of them
KEY_ID = re.compile(r"^[0-9a-f]{32}$")

# The exchanges answered this round, by this process.
places = rounds.Places()


BUDGET_KEY = "open_network.budget"
USED_KEY = "open_network.used"
MB_A_DAY = 1000  # what this server gives servers of the open network a day, unless changed
MOST_MB = 100_000


def trial() -> bool:
    """A trial on one machine or a private network (OPEN_NETWORK_TRIAL): http and private
    addresses may take part. Never on a real server."""
    return get_settings().open_network_trial


def trial_pace(settings: Settings) -> None:
    """In a trial, rounds as short as the trial asks for (each process calls this once)."""
    if settings.open_network_trial and settings.open_network_trial_round:
        rounds.ROUND = settings.open_network_trial_round
        log.warning("open network: a trial, with rounds of %d seconds", rounds.ROUND)


def can(settings: Settings) -> bool:
    """Whether this server may take part: its own address is https (or it's a trial)."""
    return settings.app_url.startswith("https://") or settings.open_network_trial


async def mb_a_day(db: AsyncSession) -> int:
    kept = await get_instance_value(db, BUDGET_KEY)
    try:
        return min(max(int(kept["mb_a_day"]), 0), MOST_MB) if isinstance(kept, dict) else MB_A_DAY
    except KeyError, TypeError, ValueError:
        return MB_A_DAY


async def set_mb_a_day(db: AsyncSession, megabytes: int) -> int:
    megabytes = min(max(int(megabytes), 0), MOST_MB)
    await put_instance_value(db, BUDGET_KEY, {"mb_a_day": megabytes})
    return megabytes


async def used_today(db: AsyncSession, now: dt.datetime | None = None) -> int:
    """Bytes given to servers of the open network so far today (UTC)."""
    kept = await get_instance_value(db, USED_KEY)
    today = (now or utcnow()).date().isoformat()
    if isinstance(kept, dict) and kept.get("day") == today:
        try:
            return int(kept.get("bytes") or 0)
        except TypeError, ValueError:
            return 0
    return 0


async def spend(db: AsyncSession, size: int, now: dt.datetime | None = None) -> None:
    """Count what was just given against today's budget. (Counted loosely when several
    answers go out at once: it's a budget, not a meter.)"""
    now = now or utcnow()
    used = await used_today(db, now)
    await put_instance_value(db, USED_KEY, {"day": now.date().isoformat(), "bytes": used + size})


async def left_today(db: AsyncSession, now: dt.datetime | None = None) -> tuple[bool, float]:
    """Whether there's budget left today, and the seconds until tomorrow's."""
    now = now or utcnow()
    tomorrow = dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time(), now.tzinfo)
    most = await mb_a_day(db) * 1_000_000
    return await used_today(db, now) < most, (tomorrow - now).total_seconds()


async def is_on(db: AsyncSession) -> bool:
    kept = await get_instance_value(db, ON_KEY)
    return bool(isinstance(kept, dict) and kept.get("on"))


async def set_on(db: AsyncSession, on: bool) -> None:
    """Take part, or stop. Stopping keeps the servers learnt of (`forget` is separate);
    starting again tries each of them afresh, whatever it did before."""
    was = await is_on(db)
    await put_instance_value(db, ON_KEY, {"on": bool(on)})
    if on and not was:
        await db.execute(update(OpenServer).values(silent=0, busy_until=None))


async def forget(db: AsyncSession) -> int:
    """Forget every server learnt of: how many there were."""
    found = await db.execute(delete(OpenServer).returning(OpenServer.key_id))
    return len(found.all())


def good_address(value: str) -> str:
    """An address of a server of the open network: https, a host, tidied. PairingError
    otherwise."""
    where = pairing.address(value)
    if urlsplit(where).scheme != "https" and not trial():
        raise PairingError("A server of the open network has an https:// address.")
    return where


async def _public_host(host: str) -> str:
    """The address to connect to for a host, if it's on the public internet."""
    try:
        addresses = await fetch.resolver(host)
    except (OSError, UnicodeError) as exc:
        raise PairingError(f"Couldn't find {host}.") from exc
    if not addresses or not all(fetch.is_public(a) for a in addresses):
        raise PairingError(f"{host} isn't on the public internet.")
    return addresses[0]


def client() -> httpx.AsyncClient:
    """For requests to servers this one only knows from others: every host is checked to be
    on the public internet and connected to as checked. Close it after use."""
    if trial():
        log.warning("open network: a trial (OPEN_NETWORK_TRIAL): private addresses are asked")
        return httpx.AsyncClient(
            headers={"User-Agent": f"Humpback/{__version__}"},
            timeout=pairing.TIMEOUT,
            follow_redirects=False,
        )
    return httpx.AsyncClient(
        transport=fetch.GuardedTransport(_public_host),
        headers={"User-Agent": f"Humpback/{__version__}"},
        timeout=pairing.TIMEOUT,
        follow_redirects=False,
    )


async def find(http: httpx.AsyncClient, address: str) -> tuple[str, str, bytes]:
    """What the server at an address says of itself, if it takes part: (name, address,
    public key). PairingError otherwise."""
    where = good_address(address)
    host = urlsplit(where).hostname
    try:
        got = await http.get(f"{where}{pairing.WELL_KNOWN}")
        got.raise_for_status()
        if len(got.content) > 20_000:
            raise ValueError("too long")
        said = got.json()
        if not isinstance(said, dict):
            raise ValueError("not an object")
        name, _, public = pairing._checked({**said, "address": where})
    except (httpx.HTTPError, ValueError) as exc:
        raise PairingError(f"{host} didn't answer as a Humpback server.") from exc
    supports = said.get("supports")
    if not isinstance(supports, list) or OPEN not in supports:
        raise PairingError(f"{name} doesn't take part in the open network.")
    return name, where, public


async def add(
    db: AsyncSession,
    http: httpx.AsyncClient,
    me: OurKey,
    address: str,
    *,
    key_id: str | None = None,
    told_by: str | None = None,
    neighbour: bool = True,
) -> OpenServer:
    """Get to know the server at an address (and only if it has the key named, when one
    is). The caller commits. PairingError says why not."""
    name, where, public = await find(http, address)
    found = signing.key_id(public)
    if key_id is not None and found != key_id:
        raise PairingError(f"{name} has another key than the one named.")
    if found == me.id:
        raise PairingError("That's this server itself.")
    row = await db.get(OpenServer, found)
    if row is not None and row.stopped_at is not None:
        raise PairingError(f"{name} was stopped: {row.problem}")
    if row is None:
        row = OpenServer(key_id=found, public_key=signing.b64(public), told_by=told_by)
        db.add(row)
    row.name, row.address, row.neighbour = name, where, neighbour
    row.silent, row.busy_until = 0, None
    return row


async def _neighbours(db: AsyncSession) -> list[OpenServer]:
    return list(
        await db.scalars(
            select(OpenServer).where(OpenServer.neighbour.is_(True)).order_by(OpenServer.key_id)
        )
    )


# --- answering ------------------------------------------------------------------------------


class Busy(Exception):
    """No place this round: the seconds until there may be one."""

    def __init__(self, again_in: float) -> None:
        super().__init__("busy")
        self.again_in = again_in


def asker(
    me: OurKey, *, method: str, path: str, query: str, body: bytes, headers: dict[str, str]
) -> tuple[str, dict[str, Any]]:
    """Who asks, for a request a server of the open network signed with the key it sends
    along: its key id, and what it said. BadSignature when it isn't signed as it should be."""
    signed = signing.read(
        method=method, path=path, query=query, body=body, headers=headers, me=me.id
    )
    try:
        said = json.loads(body)
        public = signing.unb64(str(said["key"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise BadSignature("no key sent") from exc
    if len(public) != 32 or signed.signer != signing.key_id(public) or public == me.public:
        raise BadSignature("signed with another key than the one sent")
    signed.check(public)
    return signed.signer, said


async def meet(
    db: AsyncSession,
    settings: Settings,
    me: OurKey,
    *,
    method: str,
    path: str,
    query: str,
    body: bytes,
    headers: dict[str, str],
    rng: random.Random | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Another server of the open network asks to compare notes. Its request is signed with
    the key it sends, so it has that key; nothing else it says of itself is taken, and
    nothing of it is kept. The answer: a few of this server's neighbours. BadSignature when
    it isn't signed as it should be; Busy when there's no place this round."""
    rng = rng or random.Random()  # noqa: S311 (which neighbours to name, not a secret)
    signer, _ = asker(me, method=method, path=path, query=query, body=body, headers=headers)
    mine = await _neighbours(db)
    at = now if now is not None else utcnow().timestamp()
    if not places.take(signer, any(n.key_id == signer for n in mine), at):
        raise Busy(places.again_in(at))
    reached = [n for n in mine if n.last_reached_at is not None and n.key_id != signer]
    from humpback.federation import standing  # (built on this)

    # (Its records, and those it passes on, are asked for after: humpback.federation.records.)
    return {
        "name": await keys.name(db, settings),
        "key_id": me.id,
        "servers": [
            {"address": n.address, "key_id": n.key_id} for n in rounds.pass_on(reached, rng)
        ],
        # Answers this server's own checks found wrong lately: for the asker to check too.
        "doubts": await standing.doubts_to_tell(db),
    }


# --- asking ---------------------------------------------------------------------------------


class _Told(BaseModel):
    model_config = ConfigDict(extra="ignore")
    address: str = Field(max_length=500)
    key_id: str = Field(pattern=KEY_ID.pattern)


class _Met(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key_id: str = Field(pattern=KEY_ID.pattern)
    servers: list[_Told] = Field(default_factory=list, max_length=rounds.PASSED_ON)
    doubts: list[Any] = Field(default_factory=list)  # (read one by one: standing.doubted)


async def _ask(
    http: httpx.AsyncClient,
    settings: Settings,
    name: str,
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> _Met | None:
    """Compare notes with one neighbour: what it said, or None when it didn't
    answer as it should (noted on its row: left alone for a while, longer each time)."""
    now = utcnow()
    body = json.dumps(
        {"name": name, "address": settings.app_url, "key": signing.b64(me.public)}
    ).encode()
    headers = signing.sign(me.private, me.id, method="POST", path=MEET, body=body, to=server.key_id)
    try:
        got = await http.post(
            f"{server.address}{MEET}",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        got = None
    if got is not None and got.status_code in (429, 503):
        try:
            asked = float(got.headers.get("retry-after", ""))
        except ValueError:
            asked = float(rounds.ROUND)
        wait = rounds.wait(min(max(asked, 1.0), pairing.MOST_WAIT), rng)
        server.busy_until = now + dt.timedelta(seconds=wait)
        return None
    met: _Met | None = None
    if got is not None and got.status_code == 200 and len(got.content) <= 20_000:
        try:
            met = _Met.model_validate_json(got.content)
        except ValidationError:
            met = None
    if met is None or met.key_id != server.key_id:
        server.silent += 1
        server.busy_until = now + dt.timedelta(seconds=rounds.give_up_for(server.silent, rng))
        if server.silent >= rounds.SILENT:
            server.neighbour = False
        return None
    server.silent, server.busy_until, server.last_reached_at = 0, None, now
    return met


async def _fill(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, rng: random.Random) -> None:
    """With room for more neighbours: one this server knows of already, else a paired
    server that takes part (one looked at a round)."""
    spare = list(
        await db.scalars(
            select(OpenServer).where(
                OpenServer.neighbour.is_(False),
                OpenServer.silent < rounds.SILENT,
                OpenServer.stopped_at.is_(None),
            )
        )
    )
    if spare:
        rng.choice(spare).neighbour = True
        return
    known = set(await db.scalars(select(OpenServer.key_id)))
    friends = [
        peer
        for peer in await db.scalars(select(Peer).order_by(Peer.id))
        if peer.key_id not in known and (peer.address.startswith("https://") or trial())
    ]
    if friends:
        friend = rng.choice(friends)
        try:
            await add(db, http, me, friend.address, key_id=friend.key_id)
        except PairingError as exc:
            log.debug("open network: %s", exc)


async def round_(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    rng: random.Random | None = None,
) -> dict[str, int]:
    """One round: compare notes with two neighbours, and take up what they told of by the
    rules. `http` is `client()` (or a test's). Commits. Counts, for the log."""
    rng = rng or random.Random()  # noqa: S311 (who to ask, not a secret)
    out = {
        "asked": 0, "answered": 0, "new": 0, "taken": 0,
        "records": 0, "analysis": 0, "said": 0, "texts": 0,
    }  # fmt: skip
    if not await is_on(db):
        return out
    mine = await _neighbours(db)
    if len(mine) < rounds.NEIGHBOURS:
        await _fill(db, http, me, rng)
        await db.flush()
        mine = await _neighbours(db)
    by_id = {n.key_id: n for n in mine}
    now = utcnow()
    busy = {n.key_id: n.busy_until.timestamp() for n in mine if n.busy_until is not None}
    name = await keys.name(db, settings)
    from humpback.federation import (  # (built on this)
        census,
        gigs,
        open_analysis,
        popularity,
        records,
        said,
        standing,
        texts,
        world_map,
    )

    want = await standing.wanted(db)
    await census.own(db, me)  # (this server's record of itself, made again when an hour old)
    await world_map.own(db, me, settings.data_dir)  # (...and its library's shape, daily)
    await gigs.own(db, me)  # (...and the gigs its people share)
    for key_id in rounds.pick(list(by_id), busy, now.timestamp(), rng):
        out["asked"] += 1
        met = await _ask(http, settings, name, me, by_id[key_id], rng)
        if met is None:
            continue
        told = met.servers
        out["answered"] += 1
        await standing.doubted(db, by_id[key_id], met.doubts)
        # Its records and the ones it passes on: the figures, the map, the gigs.
        out["records"] += await records.exchange(db, http, settings, me, by_id[key_id])
        out["taken"] += await standing.take(db, http, settings, me, by_id[key_id], want, rng)
        # The sound analysis of recordings this server holds and hasn't analysed.
        out["analysis"] += await open_analysis.take(db, http, settings, me, by_id[key_id], rng)
        # What it says that no source can be asked about: similar artists, styles, moods.
        out["said"] += await said.take(db, http, settings, me, by_id[key_id], rng)
        # ...and how popular tracks are, which goes by the same switches.
        out["said"] += await popularity.take(db, http, settings, me, by_id[key_id], rng)
        # What's written about artists and albums, where servers give the very same text.
        out["texts"] += await texts.take(db, http, settings, me, by_id[key_id], rng)
        current = [n.key_id for n in await _neighbours(db)]
        where = {one.key_id: one.address for one in told if one.key_id != me.id}
        after = rounds.mix(current, list(where), me.id, rng)
        for new in [k for k in after if k not in current]:
            try:
                await add(db, http, me, where[new], key_id=new, told_by=key_id)
                out["new"] += 1
            except PairingError as exc:
                log.debug("open network: %s", exc)
                after.remove(new)
        if len(after) >= len(current):  # (a place is given up only for a server that's there)
            for gone in [k for k in current if k not in after]:
                if (row := await db.get(OpenServer, gone)) is not None:
                    row.neighbour = False
        await db.flush()
    # Not without end: the servers longest known and not neighbours go first.
    count = await db.scalar(select(func.count()).select_from(OpenServer)) or 0
    if count > MOST_KNOWN:
        old = (
            select(OpenServer.key_id)
            .where(
                OpenServer.neighbour.is_(False),
                OpenServer.stopped_at.is_(None),  # (one stopped is remembered as that)
                OpenServer.checked == 0,
            )
            .order_by(OpenServer.added_at)
            .limit(count - MOST_KNOWN)
        )
        await db.execute(delete(OpenServer).where(OpenServer.key_id.in_(old)))
    await db.commit()
    return out


def turn(key_id: str, minute: int) -> tuple[bool, float]:
    """Whether a server's round falls in this minute, and how many seconds in: every fifth
    minute, at a place in the five minutes that follows from its key, so the network's
    servers don't all ask at the same moment."""
    place = int(key_id[:8], 16) % rounds.ROUND
    # (A trial's rounds can be shorter than a minute: then every minute is its turn.)
    return minute % max(1, rounds.ROUND // 60) == place // 60, float(place % 60)
