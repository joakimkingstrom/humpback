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

**Its own key.** A server takes part with a key of its own for the network
(humpback.federation.keys.network), never the one its paired servers know it by: what it
asks and answers here is signed with that key, and the records it gives are. While it takes
part, what it publishes of itself carries that key too, as `network`; through an echo
(humpback.network) the network key is the only key it shows.

**Who a server keeps.** About eight neighbours. It learns of servers only from the ones it
chose to ask, and makes a neighbour of one only after finding it at the address given, with
the key named, saying it takes part. It never keeps anything of a server that merely asked
it. One that stops answering is left for longer each time, then let go.

**Looking after itself.** A set number of exchanges answered a round, half kept for its own
neighbours; "busy, try later" to the rest. Addresses learnt from others are only ever
fetched over https, on the public internet, with no redirects followed: another server
can't point this one at the home network.

**Getting in.** An admin gives the address of one server that takes part; a paired server
that takes part counts too; and a starting list, a file anyone may publish listing servers
that take part, is read once a day while this server has room for neighbours and nobody
else to ask (`STARTING_LIST`; its address is the admin's to give, none by default).

**Blocking.** An admin may block a server: it's stopped as one whose answers kept being
wrong is (no neighbour, asked nothing, answered nothing, what it gave taken out), but by
choice, so it can be unblocked. A server can be blocked by its address before it's met.

**One budget.** Everything this server does with the open network, asking and answering,
counts against one budget a day: megabytes both ways together, and requests. With the
day's spent it asks nobody and answers "busy, try later" until the next day (UTC). Servers
without standing may spend only part of it (`STRANGERS_SHARE`): the rest is kept for this
server's own asking and for servers with standing, so strangers can't spend it all.

**How others see it.** The answer to a meeting says, in a word, how the answering server
sees the asker (`you`: new, checking, standing, long-standing or doubted; a server stopped
there is answered 403). It's kept, so the admin can see where this server stands. Counts
aren't told: a server that knew how many of its answers were found wrong could stay just
short of being stopped.

**What they may give each other** is answers from the source, believed only as far as the
giving server has earned: humpback.federation.standing.

**Records passed on.** After a meeting the asking server also asks for signed records: the
other server's own (its figures, its library's shape, the gigs its people share) and those
it holds of servers with standing: humpback.federation.records.

**Where it runs.** The rounds are the network container's (`humpback network`): everything
this server asks of servers of the network leaves from there. It says every minute that it's
running, so the admin can be told when it isn't.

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
from humpback.federation import echo, keys, pairing, rounds, signing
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
MB_A_DAY = 1000  # megabytes a day, given and taken together, unless changed
MOST_MB = 100_000
REQUESTS_A_DAY = 50_000  # requests a day, asked and answered together, unless changed
MOST_REQUESTS = 1_000_000
# Of the day's budget, the share (percent) answers to servers without standing may spend:
# the rest is kept for this server's own asking and for servers with standing.
STRANGERS_SHARE = 75
STARTING_KEY = "open_network.starting_list"
# Where the starting list is read from unless the admin gives another: nobody publishes one
# yet, so none.
STARTING_LIST: str | None = None
STARTING_MOST = 200  # servers read from a starting list
STARTING_BYTES = 200_000
BLOCKED = "Blocked by this server's admin."
# What a server may say of how it sees the one asking (a stopped one is answered 403).
SEEN_AS = ("new", "checking", "standing", "long_standing", "doubted")


def trial() -> bool:
    """A trial on one machine or a private network (OPEN_NETWORK_TRIAL): http and private
    addresses may take part. Never on a real server."""
    return get_settings().open_network_trial


def trial_pace(settings: Settings) -> None:
    """In a trial, rounds as short as the trial asks for (each process calls this once)."""
    if settings.open_network_trial and settings.open_network_trial_round:
        rounds.ROUND = settings.open_network_trial_round
        log.warning("open network: a trial, with rounds of %d seconds", rounds.ROUND)


def can(settings: Settings, through: bool) -> bool:
    """Whether this server may take part: through the echo, when there's one to connect to;
    at its address, when that's https (or it's a trial)."""
    if through:
        return bool(settings.echo_url)
    return settings.app_url.startswith("https://") or settings.open_network_trial


async def us(db: AsyncSession, settings: Settings, me: OurKey) -> dict[str, str]:
    """What this server says of itself in what it asks of servers of the network: through
    the echo, its echo address and network key alone (no name, nothing that ties it to the
    server its paired servers know); at its address, its name and address too."""
    if settings.echo_url and await through_echo(db):
        return {"address": echo.address(settings.echo_url, me.id), "key": signing.b64(me.public)}
    return {
        "name": await keys.name(db, settings),
        "address": settings.app_url,
        "key": signing.b64(me.public),
    }


def shown_as(key_id: str) -> str:
    """What a server reached through an echo is called here, having no name to give: the
    start of its key id (as on humpback.network's names, spec page 12)."""
    return key_id[:12]


def _bounded(value: Any, default: int, most: int) -> int:
    try:
        return min(max(int(value), 0), most)
    except TypeError, ValueError:
        return default


async def budget(db: AsyncSession) -> tuple[int, int]:
    """The day's budget: megabytes (given and taken together) and requests (asked and
    answered together)."""
    kept = await get_instance_value(db, BUDGET_KEY)
    kept = kept if isinstance(kept, dict) else {}
    return (
        _bounded(kept.get("mb_a_day", MB_A_DAY), MB_A_DAY, MOST_MB),
        _bounded(kept.get("requests_a_day", REQUESTS_A_DAY), REQUESTS_A_DAY, MOST_REQUESTS),
    )


async def mb_a_day(db: AsyncSession) -> int:
    return (await budget(db))[0]


async def set_budget(
    db: AsyncSession, megabytes: int | None = None, requests: int | None = None
) -> tuple[int, int]:
    """Change either half of the day's budget (None: as it is)."""
    mb, asks = await budget(db)
    mb = mb if megabytes is None else _bounded(megabytes, mb, MOST_MB)
    asks = asks if requests is None else _bounded(requests, asks, MOST_REQUESTS)
    await put_instance_value(db, BUDGET_KEY, {"mb_a_day": mb, "requests_a_day": asks})
    return mb, asks


async def set_mb_a_day(db: AsyncSession, megabytes: int) -> int:
    return (await set_budget(db, megabytes=megabytes))[0]


async def _used(db: AsyncSession, now: dt.datetime) -> dict[str, int]:
    kept = await get_instance_value(db, USED_KEY)
    if not isinstance(kept, dict) or kept.get("day") != now.date().isoformat():
        return {"given": 0, "taken": 0, "requests": 0}
    # (Before the one budget, only what was given was counted, as "bytes".)
    given = kept.get("given", kept.get("bytes", 0))
    return {
        "given": _bounded(given, 0, 2**62),
        "taken": _bounded(kept.get("taken", 0), 0, 2**62),
        "requests": _bounded(kept.get("requests", 0), 0, 2**62),
    }


async def used_today(db: AsyncSession, now: dt.datetime | None = None) -> int:
    """Bytes given to and taken from servers of the open network so far today (UTC)."""
    used = await _used(db, now or utcnow())
    return used["given"] + used["taken"]


async def requests_today(db: AsyncSession, now: dt.datetime | None = None) -> int:
    """Requests asked of and answered for servers of the open network so far today."""
    return (await _used(db, now or utcnow()))["requests"]


async def spend(
    db: AsyncSession,
    size: int,
    now: dt.datetime | None = None,
    *,
    taken: int = 0,
    requests: int = 1,
) -> None:
    """Count against today's budget: `size` bytes given, `taken` bytes taken, `requests`
    requests (an answer given is one). Counted loosely when several go at once: it's a
    budget, not a meter."""
    now = now or utcnow()
    used = await _used(db, now)
    await put_instance_value(
        db,
        USED_KEY,
        {
            "day": now.date().isoformat(),
            "given": used["given"] + size,
            "taken": used["taken"] + taken,
            "requests": used["requests"] + requests,
        },
    )


async def left_today(
    db: AsyncSession, now: dt.datetime | None = None, *, share: int = 100
) -> tuple[bool, float]:
    """Whether there's budget left today (both halves), and the seconds until tomorrow's.
    With `share`, whether what's been spent is still under that percent of it."""
    now = now or utcnow()
    tomorrow = dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time(), now.tzinfo)
    mb, asks = await budget(db)
    used = await _used(db, now)
    room = (used["given"] + used["taken"]) * 100 < mb * 1_000_000 * share and used[
        "requests"
    ] * 100 < asks * share
    return room, (tomorrow - now).total_seconds()


async def left_for(
    db: AsyncSession, row: OpenServer | None, now: dt.datetime | None = None
) -> tuple[bool, float]:
    """Whether there's budget left today for answering a server (`row`; None: one not met
    yet): all of it for one with standing, `STRANGERS_SHARE` of it for any other."""
    from humpback.federation import standing  # (built on this)

    stranger = row is None or not standing.has_standing(row, now)
    return await left_today(db, now, share=STRANGERS_SHARE if stranger else 100)


# What this server's own requests to the open network's servers took, since last counted
# (the round adds it to the day's: `count_asked`).
_asked = {"bytes": 0, "requests": 0}


class _CountedStream(httpx.AsyncByteStream):
    def __init__(self, inner: Any) -> None:
        self._inner = inner

    async def __aiter__(self) -> Any:
        async for chunk in self._inner:
            _asked["bytes"] += len(chunk)
            yield chunk

    async def aclose(self) -> None:
        await self._inner.aclose()


class Counted(httpx.AsyncBaseTransport):
    """A transport that counts what goes through it: each request, what it sent and what
    came back."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self._inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        _asked["requests"] += 1
        _asked["bytes"] += len(request.content)
        response = await self._inner.handle_async_request(request)
        response.stream = _CountedStream(response.stream)
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()


async def count_asked(db: AsyncSession, now: dt.datetime | None = None) -> None:
    """Add what this server's own requests took to the day's budget."""
    took, asks = _asked["bytes"], _asked["requests"]
    _asked["bytes"] = _asked["requests"] = 0
    if took or asks:
        await spend(db, 0, now, taken=took, requests=asks)


CONTAINER_KEY = "network_container"
CONTAINER_GONE = dt.timedelta(minutes=3)  # no word from the network container this long


async def container_seen(db: AsyncSession, now: dt.datetime | None = None) -> None:
    """The network container (humpback.network) is running: it says so every minute. The
    caller commits."""
    await put_instance_value(db, CONTAINER_KEY, {"at": (now or utcnow()).isoformat()})


async def container_running(db: AsyncSession, now: dt.datetime | None = None) -> bool:
    """Whether the network container, which runs the rounds, has said lately it's running:
    without it, taking part does nothing."""
    kept = await get_instance_value(db, CONTAINER_KEY)
    try:
        seen = dt.datetime.fromisoformat(str((kept or {}).get("at")))
    except ValueError:
        return False
    return (now or utcnow()) - seen < CONTAINER_GONE


async def is_on(db: AsyncSession) -> bool:
    kept = await get_instance_value(db, ON_KEY)
    return bool(isinstance(kept, dict) and kept.get("on"))


async def through_echo(db: AsyncSession) -> bool:
    """Whether other servers reach this one through the echo (the network container's,
    ECHO_URL), by its network key alone, rather than at its address: the admin's choice,
    through the echo unless they chose otherwise."""
    kept = await get_instance_value(db, ON_KEY)
    return not (isinstance(kept, dict) and kept.get("echo") is False)


async def set_through_echo(db: AsyncSession, echo_: bool) -> None:
    kept = await get_instance_value(db, ON_KEY)
    await put_instance_value(db, ON_KEY, {**(kept or {}), "echo": bool(echo_)})


async def set_on(db: AsyncSession, on: bool) -> None:
    """Take part, or stop. Stopping keeps the servers learnt of (`forget` is separate);
    starting again tries each of them afresh, whatever it did before."""
    was = await is_on(db)
    kept = await get_instance_value(db, ON_KEY)
    await put_instance_value(db, ON_KEY, {**(kept or {}), "on": bool(on)})
    if on and not was:
        await db.execute(update(OpenServer).values(silent=0, busy_until=None))


async def forget(db: AsyncSession) -> int:
    """Forget every server learnt of: how many there were. The blocked ones are kept, so
    they stay blocked."""
    found = await db.execute(
        delete(OpenServer).where(OpenServer.blocked_at.is_(None)).returning(OpenServer.key_id)
    )
    return len(found.all())


async def block(db: AsyncSession, server: OpenServer, now: dt.datetime | None = None) -> None:
    """Block a server: stopped as one whose answers kept being wrong is, what it gave
    taken out, but by this server's admin. The caller commits."""
    from humpback.federation import standing

    now = now or utcnow()
    if server.stopped_at is None:
        await standing.stop(db, server, now)
        server.problem = BLOCKED
    server.blocked_at = now
    server.neighbour = False


async def block_address(
    db: AsyncSession, http: httpx.AsyncClient, me: OurKey, address: str
) -> OpenServer:
    """Block the server at an address, met or not (its key is what's blocked: an address
    can change hands; an echo address names it). The caller commits. PairingError says why
    not."""
    if echo.is_echo(address.strip()):
        where = good_address(address)
        found, name, public = where.rsplit("/", 1)[1], shown_as(where.rsplit("/", 1)[1]), b""
    else:
        name, where, public = await find(http, address, taking_part=False)
        found = signing.key_id(public)
    if found == me.id:
        raise PairingError("That's this server itself.")
    row = await db.get(OpenServer, found)
    if row is None:
        # (Its key isn't known yet when it's blocked by an echo address: nor needed.)
        row = OpenServer(key_id=found, public_key=signing.b64(public), name=name, address=where)
        db.add(row)
        await db.flush()
    await block(db, row)
    return row


def unblock(server: OpenServer) -> None:
    """Undo a block. One that was stopped for its answers before it was blocked stays
    stopped."""
    server.blocked_at = None
    if server.problem == BLOCKED:
        server.stopped_at, server.problem, server.silent = None, None, 0


# --- the starting list ----------------------------------------------------------------------


async def starting_list(db: AsyncSession) -> dict[str, Any]:
    """Where the starting list is read from, and what was read: {url, read_at, servers,
    problem}."""
    kept = await get_instance_value(db, STARTING_KEY)
    kept = kept if isinstance(kept, dict) else {}
    return {
        "url": kept.get("url", STARTING_LIST),
        "read_at": kept.get("read_at"),
        "servers": [s for s in kept.get("servers") or [] if isinstance(s, dict)],
        "problem": kept.get("problem"),
    }


async def set_starting_list(db: AsyncSession, url: str | None) -> dict[str, Any]:
    """Read the starting list from another address (None or "": from none). What was read
    from the old one is forgotten."""
    url = (url or "").strip() or None
    if url is not None:
        url = good_address(url) if urlsplit(url).path in ("", "/") else _good_url(url)
    await put_instance_value(db, STARTING_KEY, {"url": url})
    return await starting_list(db)


def _good_url(value: str) -> str:
    """A file's address on the public internet: https, a host (trials: any)."""
    parts = urlsplit(value.strip())
    if parts.scheme != "https" and not trial():
        raise PairingError("A starting list has an https:// address.")
    if not parts.hostname or parts.username or parts.password:
        raise PairingError("That isn't an address.")
    return value.strip()


class _Start(BaseModel):
    model_config = ConfigDict(extra="ignore")
    address: str = Field(max_length=500)
    key_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class _Starting(BaseModel):
    model_config = ConfigDict(extra="ignore")
    servers: list[_Start] = Field(max_length=10_000)


async def _read_starting(db: AsyncSession, http: httpx.AsyncClient) -> list[dict[str, Any]]:
    """The starting list's servers: read again when a day old, else as read."""
    kept = await starting_list(db)
    url = kept["url"]
    if not url:
        return []
    read_at = kept["read_at"]
    if read_at and utcnow() - dt.datetime.fromisoformat(read_at) < dt.timedelta(days=1):
        return list(kept["servers"])
    servers: list[dict[str, Any]] = []
    problem = None
    try:
        got = await http.get(url)
        got.raise_for_status()
        if len(got.content) > STARTING_BYTES:
            raise ValueError("too long")
        listed = _Starting.model_validate(got.json()).servers[:STARTING_MOST]
        for one in listed:
            try:
                servers.append(one.model_dump() | {"address": good_address(one.address)})
            except PairingError:
                continue  # (not an address to ask: left out)
    except (httpx.HTTPError, ValueError, ValidationError) as exc:
        problem = f"It couldn't be read: {type(exc).__name__}."
        log.info("open network: the starting list: %s", exc)
    await put_instance_value(
        db,
        STARTING_KEY,
        {"url": url, "read_at": utcnow().isoformat(), "servers": servers, "problem": problem},
    )
    return servers


def good_address(value: str) -> str:
    """An address of a server of the open network: https, a host, tidied; or an echo
    address (spec page 7). PairingError otherwise."""
    if echo.is_echo(value.strip()):
        if (found := echo.where(value.strip())) is None:
            raise PairingError("That isn't an echo address: echo://<the echo>/<key id>.")
        return f"{echo.SCHEME}://{found[0]}/{found[1]}"
    where = pairing.address(value)
    if urlsplit(where).scheme != "https" and not trial():
        raise PairingError("A server of humpback.network has an https:// address.")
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

    # (Echo addresses go through the echo, while this process is connected to one.)
    def through(other: httpx.AsyncBaseTransport) -> httpx.AsyncBaseTransport:
        link = echo.connected
        return Counted(echo.Transport(link, other) if link is not None else other)

    if trial():
        log.warning("open network: a trial (OPEN_NETWORK_TRIAL): private addresses are asked")
        return httpx.AsyncClient(
            transport=through(httpx.AsyncHTTPTransport()),
            headers={"User-Agent": f"Humpback/{__version__}"},
            timeout=pairing.TIMEOUT,
            follow_redirects=False,
        )
    return httpx.AsyncClient(
        transport=through(fetch.GuardedTransport(_public_host)),
        headers={"User-Agent": f"Humpback/{__version__}"},
        timeout=pairing.TIMEOUT,
        follow_redirects=False,
    )


def network_said(me: OurKey) -> dict[str, str]:
    """The key this server takes part with, as `network` in what it publishes of itself."""
    return {"key": signing.b64(me.public), "key_id": me.id}


def _network_key(said: dict[str, Any], public: bytes) -> bytes:
    """The key a server takes part with: `network`'s, or (through an echo, where the
    network key is the only one shown) its key."""
    network = said.get("network")
    if network is None:
        return public
    if not isinstance(network, dict):
        raise ValueError("not a network key")
    found = signing.unb64(str(network.get("key")))
    if len(found) != 32 or network.get("key_id") != signing.key_id(found):
        raise ValueError("not a network key")
    return found


async def find(
    http: httpx.AsyncClient, address: str, *, taking_part: bool = True, paired: str | None = None
) -> tuple[str, str, bytes]:
    """What the server at an address says of itself, if it takes part (or at all, with
    `taking_part` False): (name, address, the key it takes part with). With `paired`, only
    if its own key (the one it's paired by) has that id. PairingError otherwise."""
    where = good_address(address)
    host = shown_as(where.rsplit("/", 1)[1]) if echo.is_echo(where) else urlsplit(where).hostname
    try:
        got = await http.get(f"{where}{pairing.WELL_KNOWN}")
        got.raise_for_status()
        if len(got.content) > 20_000:
            raise ValueError("too long")
        said = got.json()
        if not isinstance(said, dict):
            raise ValueError("not an object")
        if echo.is_echo(where):
            # Through an echo a server shows its network key alone, under the id it's
            # reached by, and no name.
            own = public = signing.unb64(str(said["key"]))
            name = shown_as(where.rsplit("/", 1)[1])
            if signing.key_id(public) != where.rsplit("/", 1)[1] or said.get("key_id") != (
                signing.key_id(public)
            ):
                raise ValueError("another key than the one it's reached by")
        else:
            name, _, own = pairing._checked({**said, "address": where})
            public = _network_key(said, own)
    except (httpx.HTTPError, ValueError, KeyError, BadSignature) as exc:
        raise PairingError(f"{host} didn't answer as a Humpback server.") from exc
    if paired is not None and signing.key_id(own) != paired:
        raise PairingError(f"{name} has another key than the one it's paired by.")
    supports = said.get("supports")
    if taking_part and (not isinstance(supports, list) or OPEN not in supports):
        raise PairingError(f"{name} doesn't take part in humpback.network.")
    return name, where, public


async def add(
    db: AsyncSession,
    http: httpx.AsyncClient,
    me: OurKey,
    address: str,
    *,
    key_id: str | None = None,
    paired: str | None = None,
    told_by: str | None = None,
    neighbour: bool = True,
) -> OpenServer:
    """Get to know the server at an address (and only if it takes part with the key named,
    when one is, or is the paired server with the key id `paired`). The caller commits.
    PairingError says why not."""
    name, where, public = await find(http, address, paired=paired)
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
    row.echo_group = await _echo_group(where)
    return row


async def _echo_group(address: str) -> str | None:
    """For a server reached through an echo: the network it connects from, as the echo
    tells it apart (spec page 13)."""
    link, found = echo.connected, echo.where(address)
    if link is None or found is None:
        return None
    try:
        there = await link.look(found[1])
    except echo.EchoError:
        return None
    return there.group if there is not None else None


async def also_met(db: AsyncSession, paired: set[str]) -> set[str]:
    """The keys paired servers (named by the keys they're paired by) were met by on
    humpback.network, where they take part with keys of their own: the servers met at their
    addresses. A server both paired and met is then counted once."""
    if not paired:
        return set()
    at = select(Peer.address).where(Peer.key_id.in_(paired))
    return set(await db.scalars(select(OpenServer.key_id).where(OpenServer.address.in_(at))))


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
    it isn't signed as it should be; Busy when there's no place this round, or the day's
    budget is spent; standing.Stopped when the asker was stopped or blocked here."""
    from humpback.federation import proofs, standing  # (built on this)

    rng = rng or random.Random()  # noqa: S311 (which neighbours to name, not a secret)
    signer, _ = asker(me, method=method, path=path, query=query, body=body, headers=headers)
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    room, until = await left_for(db, row)
    if not room:
        raise Busy(until)
    mine = await _neighbours(db)
    at = now if now is not None else utcnow().timestamp()
    if not places.take(signer, any(n.key_id == signer for n in mine), at):
        raise Busy(places.again_in(at))
    reached = [n for n in mine if n.last_reached_at is not None and n.key_id != signer]
    await spend(db, 0)
    # (Its records, and those it passes on, are asked for after: humpback.federation.records.)
    said = await us(db, settings, me)
    return {
        **({"name": said["name"]} if "name" in said else {}),
        "key_id": me.id,
        "servers": [
            {"address": n.address, "key_id": n.key_id} for n in rounds.pass_on(reached, rng)
        ],
        # Answers this server's own checks found wrong lately: for the asker to check too.
        "doubts": await standing.doubts_to_tell(db),
        # Proof that servers lie, from two packs each signed: for anyone to check.
        "proofs": await proofs.to_tell(db),
        # How this server sees the asker, in a word.
        "you": standing.status(row) if row is not None else "new",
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
    proofs: list[Any] = Field(default_factory=list)  # (read one by one: proofs.heard)
    you: str | None = Field(default=None, max_length=20)


async def _ask(
    http: httpx.AsyncClient,
    settings: Settings,
    said: dict[str, str],
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> _Met | None:
    """Compare notes with one neighbour: what it said, or None when it didn't
    answer as it should (noted on its row: left alone for a while, longer each time)."""
    now = utcnow()
    body = json.dumps(said).encode()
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
    if got is not None and got.status_code == 403:
        server.sees_us, server.sees_us_at = "stopped", now  # (it answers this server nothing)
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
    if met.you in SEEN_AS:
        server.sees_us, server.sees_us_at = met.you, now
    return met


WAITING_KEY = "open_network.waiting"
MOST_WAITING = 20


async def waiting(db: AsyncSession) -> dict[str, Any]:
    """Echo addresses an admin gave, for the network container to look up at its next round
    (the web app can't reach the echo), and what went wrong with the last that failed."""
    kept = await get_instance_value(db, WAITING_KEY)
    kept = kept if isinstance(kept, dict) else {}
    addresses = kept.get("addresses")
    return {
        "addresses": [str(a) for a in addresses] if isinstance(addresses, list) else [],
        "problem": kept.get("problem") if isinstance(kept.get("problem"), str) else None,
    }


async def wait_for(db: AsyncSession, address: str) -> None:
    """An echo address an admin gave: looked up at the network container's next round. The
    caller commits. PairingError when it isn't one."""
    where = good_address(address)
    kept = await waiting(db)
    others = [a for a in kept["addresses"] if a != where]
    addresses = [*others[-(MOST_WAITING - 1) :], where]
    await put_instance_value(db, WAITING_KEY, {"addresses": addresses, "problem": None})


async def _add_waiting(db: AsyncSession, http: httpx.AsyncClient, me: OurKey) -> None:
    kept = await waiting(db)
    problem = kept["problem"]
    for address in kept["addresses"]:
        try:
            await add(db, http, me, address)
        except PairingError as exc:
            problem = f"{address}: {exc}"
            log.info("open network: %s", problem)
    if kept["addresses"]:
        await put_instance_value(db, WAITING_KEY, {"addresses": [], "problem": problem})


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
    # (A paired server takes part with another key than the one it's paired by: one known
    # here already is known at its address.)
    known_at = set(await db.scalars(select(OpenServer.address)))
    friends = [
        peer
        for peer in await db.scalars(select(Peer).order_by(Peer.id))
        if peer.address not in known_at and (peer.address.startswith("https://") or trial())
    ]
    if friends:
        friend = rng.choice(friends)
        try:
            await add(db, http, me, friend.address, paired=friend.key_id)
            return
        except PairingError as exc:
            log.debug("open network: %s", exc)
    # Nobody else to ask: one from the starting list this server doesn't know yet.
    listed = [s for s in await _read_starting(db, http) if (s.get("key_id") or "") not in known]
    if listed:
        start = rng.choice(listed)
        try:
            await add(db, http, me, start["address"], key_id=start.get("key_id"))
        except PairingError as exc:
            log.debug("open network: the starting list: %s", exc)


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
    # The day's budget spent: nobody is asked until tomorrow.
    if not (await left_today(db))[0]:
        return out
    await _add_waiting(db, http, me)  # (echo addresses an admin gave)
    mine = await _neighbours(db)
    if len(mine) < rounds.NEIGHBOURS:
        await _fill(db, http, me, rng)
        await db.flush()
        mine = await _neighbours(db)
    by_id = {n.key_id: n for n in mine}
    now = utcnow()
    busy = {n.key_id: n.busy_until.timestamp() for n in mine if n.busy_until is not None}
    ours = await us(db, settings, me)
    from humpback.federation import (  # (built on this)
        album_ratings,
        census,
        gigs,
        open_analysis,
        open_dials,
        open_pictures,
        popularity,
        proofs,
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
        met = await _ask(http, settings, ours, me, by_id[key_id], rng)
        if met is None:
            continue
        told = met.servers
        out["answered"] += 1
        await standing.doubted(db, by_id[key_id], met.doubts)
        # Proofs told of, and doubts that may make one with an answer held here.
        await proofs.heard(db, http, settings, me, by_id[key_id], met.doubts, met.proofs)
        # Its records and the ones it passes on: the figures, the map, the gigs.
        out["records"] += await records.exchange(db, http, settings, me, by_id[key_id])
        out["taken"] += await standing.take(db, http, settings, me, by_id[key_id], want, rng)
        # The sound analysis of recordings this server holds and hasn't analysed.
        out["analysis"] += await open_analysis.take(db, http, settings, me, by_id[key_id], rng)
        # ...and what its listeners taught the dials, once a week.
        out["analysis"] += await open_dials.take(db, http, settings, me, by_id[key_id])
        # What it says that no source can be asked about: similar artists, styles, moods.
        out["said"] += await said.take(db, http, settings, me, by_id[key_id], rng)
        # ...and how popular tracks are, which goes by the same switches.
        out["said"] += await popularity.take(db, http, settings, me, by_id[key_id], rng)
        # Which of fanart.tv's pictures its people chose for artists: counted, not agreed.
        out["said"] += await open_pictures.take(db, http, settings, me, by_id[key_id], rng)
        # What's written about artists and albums, where servers give the very same text.
        out["texts"] += await texts.take(db, http, settings, me, by_id[key_id], rng)
        # ...and how sources rate albums, where servers say about the same.
        out["texts"] += await album_ratings.take(db, http, settings, me, by_id[key_id], rng)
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
    await count_asked(db)
    await db.commit()
    return out


def turn(key_id: str, minute: int) -> tuple[bool, float]:
    """Whether a server's round falls in this minute, and how many seconds in: every fifth
    minute, at a place in the five minutes that follows from its key, so the network's
    servers don't all ask at the same moment."""
    place = int(key_id[:8], 16) % rounds.ROUND
    # (A trial's rounds can be shorter than a minute: then every minute is its turn.)
    return minute % max(1, rounds.ROUND // 60) == place // 60, float(place % 60)
