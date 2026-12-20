"""Earned trust: what a server of the open network must do before anything it says counts.

A server nobody here paired with is believed about nothing. This is how one comes to have
**standing**, which is what later steps go by (using what several such servers agree on):

**Answers, by the bucket.** Every key a claim can have falls in one of 256 buckets (the
first byte of its SHA-256). At a round's meeting this server asks the neighbour for a
bucket or a few (two pages' worth of answers, four requests at most) of what it fetched
from the source itself: `POST /federation/open/claims`, signed
like the meeting, answered with a pack the neighbour signs. A bucket is asked for because
this server wants something in it, but which thing isn't said: asking shows little of
what's in the library. Only answers to what this server would otherwise ask the source
are kept, apart from everything else (`open_claims`), and nothing uses them.

**Checks.** A few of each server's answers a day are asked of the source as well. What
the source says is this server's own answer from then on (it was going to ask anyway),
and every server's answer to that key is judged by it: matched, or not. Once judged, the
answers are let go; the counts stay on the server.

**Slightly off.** An answer that differs from the source's by a spelling, an accent or how
exact a date is (humpback.federation.metadata.compare) isn't right, and earns nothing; but
sources are tidied all the time, so it isn't held against the server either.

**Standing** is fifty answers that matched, the first of them at least three weeks ago,
and not being stopped. It costs a newcomer weeks and real lookups; a thousand fresh
servers have none.

**Stopping.** When mismatches keep coming (three, and more than a tenth of what was
checked: an honest edit at the source explains one, not a run), the server is stopped:
what it gave is taken out, it's no neighbour, nothing more is asked of it or answered to
it, and the signed packs with the mismatches are kept as evidence.

**Agreement.** An answer is used without this server asking the source when three servers
with standing give it alike (to the letter, genres aside) and sit on unrelated networks:
address ranges, so a thousand servers at one hosting company count as one. What's agreed
(`agreed_claims`) goes by the owner's rules for "the network" (humpback.claims): offered
for review unless the owner says to fill blanks with it, and only ever for what an album's
tags hold. It's still checked a few a day like any answer, and the source's own answer
takes its place the moment this server has it.

**More servers, more time, more sure.** An answer that's agreed becomes **established**
when five servers on unrelated networks give it alike and each of those answers has been
held here for thirty days: time in which this server's checks, and everyone else's, could
have found it wrong. Only servers that asked the source themselves count (a check is that
too: what a server finds when checking is its own answer from then on, and it gives it to
others like any other). A copy of someone's answer is nobody's evidence. The owner's "fill
blanks" for the network puts in only what's established; what's merely agreed is offered.

**Three attacks, and what meets them.** *A burst of new servers*: none has standing, so
what they say alike is agreed by nobody, their records aren't in the network's figures
(humpback.federation.census), and where a key's places are all taken, a server with
standing takes one of theirs. *A server that earns standing and then lies*: five
mismatches in fourteen days stop it however many matched before, and while it stands, an
answer it gives differently from the others with standing is agreed by nobody. *A server
that tells different servers different things*: each server judges what it was itself
told, against the source, so the lied-to ones stop it and the others were told the truth.

**Doubts.** A server whose own check found an answer wrong says so to those it meets: the
key, and whose answer it was. A doubt from a server with standing isn't believed, only
acted on: that server's answer to the key counts for nothing here until this server has
asked the source itself, which it does before its other checks. A server tells only of
mismatches its own checks found, so a doubt travels no faster than real lookups confirm
it, and a made-up one costs a lookup and changes nothing.

Not here yet: proving from two signed packs alone that a server told two servers
different things (each server's own checks catch what it was told).
"""

from __future__ import annotations

import asyncio
import binascii
import datetime as dt
import hashlib
import ipaddress
import json
import logging
import random
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import claims, musicbrainz
from humpback.artwork import fetch
from humpback.config import Settings
from humpback.db.models import (
    AgreedClaim,
    AlbumRating,
    ArtistArea,
    Claim,
    ClaimPack,
    NetworkAlbumRating,
    NetworkDial,
    NetworkPopularity,
    NetworkText,
    OpenClaim,
    OpenServer,
    Peer,
    Said,
)
from humpback.db.models.base import utcnow
from humpback.federation import buoy, metadata, open_network, pairing, rounds, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

CLAIMS = "/federation/open/claims"
BUCKETS = 256
PAGES = 2  # pages' worth of answers taken at one meeting...
FOLLOWS = 4  # ...in at most this many requests (several buckets, when they're small)
AGAIN_DAYS = 7  # before a bucket is asked of the same server again
MOST_A_KEY = 8  # servers whose answer to one key is kept
RECENT_STOP = 5  # mismatches in RECENT_DAYS that stop a server, however long its record
RECENT_DAYS = 14
A_DAY = 3  # of one server's answers asked of the source a day
CHECKS = 12  # a run
EARN = 50  # answers that matched before a server has standing...
EARN_DAYS = 21  # ...and the days since the first of them
LONG_DAYS = 90  # standing held this long is "long-standing" (a name: it changes nothing)
AGREE = 3  # servers with standing, on unrelated networks, that must give an answer alike
ESTABLISH = 5  # ...and how many for it to be established,
ESTABLISH_DAYS = 30  # each of their answers held here this long
AGREED, ESTABLISHED = "agreed", "established"
DOUBTS = 20  # doubts told at a meeting, and taken from one
DOUBT_DAYS = 14  # how long a mismatch found here is told of
DOUBT_CHECKS = 5  # doubted answers asked of the source a run, before the others
KEY_ID = open_network.KEY_ID
KINDS = (claims.RELEASE, claims.COVER, claims.COUNTRY)  # (members are looked up when shown)
PAUSE = 1.0


def bucket(key: str) -> int:
    """Which of the 256 buckets a claim's key is in."""
    return hashlib.sha256(key.encode()).digest()[0]


def has_standing(server: OpenServer, now: dt.datetime | None = None) -> bool:
    """Whether a server of the open network has earned standing."""
    now = now or utcnow()
    return (
        server.stopped_at is None
        and server.ok_since is not None
        and server.checked - server.mismatches - server.near >= EARN
        and now - server.ok_since >= dt.timedelta(days=EARN_DAYS)
    )


def status(server: OpenServer, now: dt.datetime | None = None) -> str:
    """How far this server trusts another, in a word, from what it has itself seen of it:
    `stopped`; `doubted` (an answer of its didn't match lately, not enough to stop it);
    `long_standing` (standing for `LONG_DAYS`); `standing`; `checking` (some of its answers
    have been checked); `new`. It's this server's own view: there is no rank for all."""
    now = now or utcnow()
    if server.blocked_at is not None:
        return "blocked"
    if server.stopped_at is not None:
        return "stopped"
    since = (now - dt.timedelta(days=RECENT_DAYS)).isoformat()
    if any(str(e.get("at") or "") >= since for e in server.evidence or [] if isinstance(e, dict)):
        return "doubted"
    if has_standing(server, now):
        earned = (server.ok_since or now) + dt.timedelta(days=EARN_DAYS)
        return "long_standing" if now - earned >= dt.timedelta(days=LONG_DAYS) else "standing"
    return "checking" if server.checked > 0 else "new"


# --- giving ---------------------------------------------------------------------------------


class Stopped(Exception):
    """The asking server was stopped here: it's answered nothing."""


class _Wants(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bucket: int = Field(ge=0, lt=BUCKETS)
    after: str | None = Field(default=None, max_length=60)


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
    """A server of the open network asks for a bucket of what this one fetched from the
    source itself: a signed pack of up to a page, and the key to go on after when there's
    more. BadSignature, Busy (no place this round), Stopped, or ValueError (not a bucket)."""
    signer, said = await open_network.asker(
        db, me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        wants = _Wants.model_validate(said)
    except ValidationError as exc:
        raise ValueError("not a bucket") from exc
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise Stopped
    # The day's budget for the open network is spent: tomorrow (the asker waits less long
    # than that at a time, and asks someone else meanwhile).
    room, until = await open_network.left_for(db, row)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    # Part of the exchange a meeting this round began, or an exchange of its own.
    places = open_network.places
    if not places.follow(signer, FOLLOWS, at) and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    mine = sorted(
        key
        for key in await metadata.held(db)
        if bucket(key) == wants.bucket and (wants.after is None or key > wants.after)
    )
    page = mine[: metadata.PAGE]
    out = await metadata.pack(db, me, page)
    out["next"] = page[-1] if len(mine) > len(page) else None
    await open_network.spend(db, len(out["pack"]) + len(out["signature"]))
    return out


# --- taking ---------------------------------------------------------------------------------


async def wanted(db: AsyncSession) -> dict[int, set[str]]:
    """What this server would otherwise ask the source and the owner's rules have a use for
    from the open network, by bucket."""
    out: dict[int, set[str]] = {}
    for key in await metadata.wanted(db, claims.NETWORK):
        if key.split("/", 1)[0] in KINDS:
            out.setdefault(bucket(key), set()).add(key)
    return out


def _read(
    server: OpenServer, answer: Any, which: int, after: str | None
) -> tuple[str, str, list[metadata._ClaimIn], str | None]:
    """A bucket's page as a server gave it: the pack's text, its signature, its claims and
    the key to go on after. PairingError when it isn't signed by the server, or isn't what
    was asked for."""
    unreadable = PairingError(f"{server.name} gave answers that can't be read.")
    if not isinstance(answer, dict):
        raise unreadable
    body, signature, more = answer.get("pack"), answer.get("signature"), answer.get("next")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > 8_000_000:
        raise unreadable
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(server.public_key))
        public.verify(signing.unb64(signature), metadata.SIGNS + body.encode())
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{server.name} gave answers it hadn't signed.") from exc
    try:
        read = metadata._PackIn.model_validate_json(body)
    except ValidationError as exc:
        raise unreadable from exc
    if read.signer != server.key_id:
        raise unreadable
    last = after or ""
    for claim in read.claims:
        if bucket(claim.key) != which or claim.key <= last:
            raise unreadable
        if claim.asked != claims.asked(claim.key):
            raise unreadable
        last = claim.key
    if more is not None and (
        not isinstance(more, str) or not claims.KEY.match(more) or more < last
    ):
        raise unreadable
    return body, signature, read.claims, more


async def _keep(
    db: AsyncSession,
    server: OpenServer,
    body: str,
    signature: str,
    given: list[metadata._ClaimIn],
    now: dt.datetime,
) -> int:
    """Keep a server's answers to what this one wants, apart and unused. How many."""
    unreadable = PairingError(f"{server.name} gave answers that can't be read.")
    if not given:
        return 0
    full = set(
        await db.scalars(
            select(OpenClaim.key)
            .where(OpenClaim.key.in_([c.key for c in given]), OpenClaim.server != server.key_id)
            .group_by(OpenClaim.key)
            .having(func.count() >= MOST_A_KEY)
        )
    )
    if full and has_standing(server, now):
        # A crowd of new servers got there first: a server with standing takes the place
        # of one without, so a crowd can't shut out the answers that count.
        without = [
            s.key_id
            for s in await db.scalars(select(OpenServer).where(OpenServer.key_id != server.key_id))
            if not has_standing(s, now)
        ]
        for key in sorted(full):
            newest = await db.scalar(
                select(OpenClaim)
                .where(OpenClaim.key == key, OpenClaim.server.in_(without))
                .order_by(OpenClaim.got_at.desc(), OpenClaim.id.desc())
                .limit(1)
            )
            if newest is not None:
                await db.delete(newest)
                full.discard(key)
        await db.flush()
    named = hashlib.sha256(body.encode()).hexdigest()
    # One lookup answered two ways, to this server: proof that it lies (it's stopped).
    from humpback.federation import proofs  # (built on this)

    if await proofs.within(db, server, body, signature, given, now):
        return 0
    rows = []
    for claim in given:
        if claim.key in full:
            continue
        try:
            value = metadata.clean(claim.key, claim.value)
            fetched = dt.datetime.fromisoformat(claim.fetched)
        except ValueError as exc:
            raise unreadable from exc
        if fetched.tzinfo is None or fetched > now + dt.timedelta(minutes=5):
            raise unreadable
        rows.append(
            {"key": claim.key, "server": server.key_id, "value": value, "fetched_at": fetched,
             "pack": named, "got_at": now}
        )  # fmt: skip
    if not rows:
        return 0
    await db.execute(
        insert(ClaimPack)
        .values(
            hash=named, peer_id=None, peer_name=server.name, key_id=server.key_id,
            public_key=server.public_key, signature=signature, body=body, claims=len(rows),
        )
        .on_conflict_do_nothing()
    )  # fmt: skip
    stmt = insert(OpenClaim).values(rows)
    await db.execute(
        stmt.on_conflict_do_update(
            constraint="uq_open_claims",
            set_={n: stmt.excluded[n] for n in ("value", "fetched_at", "pack")}
            | {
                # (How long this server has had *this* answer: not reset by getting it again.)
                "got_at": case(
                    (OpenClaim.value == stmt.excluded.value, OpenClaim.got_at),
                    else_=stmt.excluded.got_at,
                ),
                "doubted_at": case(
                    (OpenClaim.value == stmt.excluded.value, OpenClaim.doubted_at), else_=None
                ),
            },
        )
    )
    return len(rows)


async def _ask(
    http: httpx.AsyncClient,
    settings: Settings,
    us: dict[str, str],
    me: OurKey,
    server: OpenServer,
    which: int,
    after: str | None,
    rng: random.Random,
) -> Any:
    """One page of a bucket from a server: its answer, or None when it gave none (busy is
    noted on its row, as at a meeting)."""
    said: dict[str, Any] = {
        **us,
        "bucket": which,
    }  # fmt: skip
    if after is not None:
        said["after"] = after
    body = json.dumps(said).encode()
    headers = signing.sign(
        me.private, me.id, method="POST", path=CLAIMS, body=body, to=server.key_id
    )
    try:
        got = await http.post(
            f"{server.address}{CLAIMS}",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        return None
    if got.status_code in (429, 503):
        try:
            asked = float(got.headers.get("retry-after", ""))
        except ValueError:
            asked = float(rounds.ROUND)
        wait = rounds.wait(min(max(asked, 1.0), pairing.MOST_WAIT), rng)
        server.busy_until = utcnow() + dt.timedelta(seconds=wait)
        return None
    if got.status_code != 200 or len(got.content) > 8_100_000:
        return None
    try:
        return got.json()
    except ValueError:
        return None


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
    want: dict[int, set[str]],
    rng: random.Random,
) -> int:
    """After meeting a neighbour: ask it for buckets this server wants something from and
    hasn't asked it for lately, two pages' worth of answers in four requests at most. A
    small giver's buckets are small, so several fit; a big giver's bucket is gone on with
    at the next meeting. Returns how many answers were kept. The caller commits."""
    if server.stopped_at is not None or not want:
        return 0
    if await db.scalar(select(Peer.id).where(Peer.key_id == server.key_id)) is not None:
        return 0  # (a paired server is asked as one: humpback.federation.metadata)
    now = utcnow()
    asked: dict[str, Any] = dict(server.asked or {})
    again = now - dt.timedelta(days=AGAIN_DAYS)

    def state(b: int) -> tuple[int, str | None]:
        """0: a bucket begun and not finished (where to go on after); 1: not asked for, or
        not lately; 2: asked lately, nothing to do."""
        had = asked.get(str(b))
        if isinstance(had, dict):
            return 0, str(had.get("after") or "") or None
        if had is None or dt.datetime.fromisoformat(str(had)) < again:
            return 1, None
        return 2, None

    # Unfinished buckets first, then the others in any order.
    due = sorted((b for b in want if state(b)[0] < 2), key=lambda b: (state(b)[0], rng.random()))
    if not due:
        return 0
    us = await open_network.us(db, settings, me)
    kept = got = asks = 0
    try:
        for which in due:
            after = state(which)[1]
            while asks < FOLLOWS and got < PAGES * metadata.PAGE:
                asks += 1
                answer = await _ask(http, settings, us, me, server, which, after, rng)
                if answer is None:
                    raise _Enough
                body, signature, given, after = _read(server, answer, which, after)
                got += len(given)
                mine = [claim for claim in given if claim.key in want[which]]
                kept += await _keep(db, server, body, signature, mine, now)
                if after is None:
                    asked[str(which)] = now.isoformat()
                    break
                # More of this bucket than a meeting takes: gone on with at the next.
                asked[str(which)] = {"at": now.isoformat(), "after": after}
            else:
                break
    except _Enough:
        pass
    except PairingError as exc:
        # A page that isn't as it should be: nothing of it is kept, the bucket isn't asked
        # for again for a while, and that's all for this meeting.
        asked[str(which)] = now.isoformat()
        log.info("open network: %s", exc)
    server.asked = asked
    server.taken += kept
    return kept


class _Enough(Exception):
    """The server gave no answer: that's all for this meeting."""


# --- checking -------------------------------------------------------------------------------


async def stop(db: AsyncSession, server: OpenServer, now: dt.datetime) -> None:
    """Too many of a server's answers didn't match the source: it's no neighbour, what it
    gave is taken out, and nothing more is asked of it or answered to it."""
    server.stopped_at = now
    server.neighbour = False
    server.problem = (
        f"{server.mismatches} of the {server.checked} answers checked weren't what the source says."
    )
    await db.execute(delete(OpenClaim).where(OpenClaim.server == server.key_id))
    await db.execute(delete(Said).where(Said.server == server.key_id))
    await db.execute(delete(NetworkText).where(NetworkText.server == server.key_id))
    await db.execute(delete(NetworkPopularity).where(NetworkPopularity.server == server.key_id))
    # (The ratings taken with its word go first, while what it said still names them.)
    await db.execute(
        delete(AlbumRating).where(
            AlbumRating.network.is_(True),
            AlbumRating.given_by.is_(None),
            AlbumRating.mbid.in_(
                select(NetworkAlbumRating.mbid).where(NetworkAlbumRating.server == server.key_id)
            ),
        )
    )
    await db.execute(delete(NetworkAlbumRating).where(NetworkAlbumRating.server == server.key_id))
    await db.execute(delete(NetworkDial).where(NetworkDial.server == server.key_id))
    # (And the sound analysis it gave: the tracks wait for our own, or another server's.)
    from humpback.config import get_settings
    from humpback.federation import open_analysis

    await open_analysis.forget(db, get_settings().data_dir, server.key_id)


async def found_wrong(
    db: AsyncSession, server: OpenServer, evidence: dict[str, Any], now: dt.datetime
) -> bool:
    """Something a server gave turned out wrong (the caller has counted it as checked): a
    mismatch against it, kept as evidence, and the server stopped when that's too many.
    Returns whether it was stopped."""
    since = (now - dt.timedelta(days=RECENT_DAYS)).isoformat()
    server.mismatches += 1
    server.evidence = [{**evidence, "at": now.isoformat()}, *server.evidence][
        : metadata.MOST_EVIDENCE
    ]
    recent = sum(1 for e in server.evidence if e["at"] >= since)
    if (
        server.mismatches >= metadata.STOP_AT
        and server.mismatches > server.checked * metadata.STOP_SHARE
    ) or recent >= RECENT_STOP:
        await db.flush()
        await stop(db, server, now)
        log.warning("open network: %s stopped: %s", server.name, server.problem)
        return True
    return False


async def judge(db: AsyncSession, key: str, found: dict[str, Any], now: dt.datetime) -> list[str]:
    """The source's answer to a key is known: every server's answer to it is judged by it,
    and let go. Returns the servers stopped for it."""
    stopped: list[str] = []
    packs: set[str] = set()
    since = (now - dt.timedelta(days=RECENT_DAYS)).isoformat()
    # (Whatever was agreed about it: this server has the source's own answer now.)
    await db.execute(delete(AgreedClaim).where(AgreedClaim.key == key))
    for claim in list(await db.scalars(select(OpenClaim).where(OpenClaim.key == key))):
        server = await db.get(OpenServer, claim.server)
        packs.add(claim.pack)
        await db.delete(claim)
        if server is None or server.stopped_at is not None:
            continue
        server.checked += 1
        how = metadata.compare(key, claim.value, found)
        if how == metadata.SAME:
            if server.ok_since is None:
                server.ok_since = now
            continue
        if how == metadata.NEAR:
            # Off by a spelling or an accent: not right, so it earns nothing, but nothing
            # a server is stopped for.
            server.near += 1
            continue
        server.mismatches += 1
        server.evidence = [
            {"key": key, "said": claim.value, "found": found, "pack": claim.pack,
             "at": now.isoformat()},
            *server.evidence,
        ][: metadata.MOST_EVIDENCE]  # fmt: skip
        await db.execute(update(ClaimPack).where(ClaimPack.hash == claim.pack).values(flagged=True))
        recent = sum(1 for e in server.evidence if e["at"] >= since)
        if (
            server.mismatches >= metadata.STOP_AT
            and server.mismatches > server.checked * metadata.STOP_SHARE
        ) or recent >= RECENT_STOP:  # (a long good record doesn't buy a run of lies)
            await db.flush()
            await stop(db, server, now)
            stopped.append(server.key_id)
            log.warning("open network: %s stopped: %s", server.name, server.problem)
    await db.flush()
    # A pack nothing refers to any more, and that isn't evidence, has done its work.
    if packs:
        await db.execute(
            delete(ClaimPack).where(
                ClaimPack.hash.in_(packs),
                ClaimPack.peer_id.is_(None),
                ClaimPack.flagged.is_(False),
                ClaimPack.hash.not_in(select(OpenClaim.pack)),
                ClaimPack.hash.not_in(select(Claim.pack).where(Claim.pack.is_not(None))),
            )
        )
    return stopped


async def settle(db: AsyncSession) -> list[str]:
    """Answers to what this server has meanwhile asked the source itself (its own lookups
    got there first): judged by that, at no cost. Returns the servers stopped."""
    now = utcnow()
    stopped: list[str] = []
    own = await db.execute(
        select(Claim.key, Claim.value)
        .where(Claim.peer_id.is_(None), Claim.key.in_(select(OpenClaim.key)))
        .order_by(Claim.key)
    )
    for key, value in own.all():
        stopped += await judge(db, key, value, now)
    areas = await db.execute(
        select(ArtistArea.key, ArtistArea.country_code)
        .where(
            ArtistArea.peer_id.is_(None),
            func.concat(f"{claims.COUNTRY}/", func.substr(ArtistArea.key, 6)).in_(
                select(OpenClaim.key)
            ),
        )
        .order_by(ArtistArea.key)
    )
    for key, code in areas.all():
        stopped += await judge(db, f"{claims.COUNTRY}/{key[5:]}", {"code": code}, now)
    return stopped


async def network_of(address: str) -> str | None:
    """The network a server's address is on: the range its host's first address is in (a
    /16, or a /32 for IPv6). None when the host can't be found."""
    host = urlsplit(address).hostname
    if not host:
        return None
    if open_network.trial():
        return urlsplit(address).netloc  # (a trial's servers are all on one network)
    try:
        found = sorted(await fetch.resolver(host))
    except OSError, UnicodeError:
        return None
    for one in found:
        try:
            ip = ipaddress.ip_address(one.split("%")[0])
        except ValueError:
            continue
        size = 16 if ip.version == 4 else 32
        return str(ipaddress.ip_network(f"{ip}/{size}", strict=False))
    return None


# Names under which many people's servers live: there, the label before it is the owner's.
SHARED_NAMES = frozenset(
    {
        "humpback.network", "duckdns.org", "ts.net", "ddns.net", "no-ip.org", "dyndns.org",
        "synology.me", "myds.me", "nip.io", "sslip.io", "co.uk", "org.uk", "me.uk", "com.au",
        "net.au", "co.nz", "co.jp", "com.br", "co.za",
    }
)  # fmt: skip


def site_of(address: str) -> str | None:
    """Whose name a server's address is under: `music.example.org` and `two.example.org`
    are both `example.org`'s. None for an address that's a number."""
    if buoy.is_buoy(address):
        return None  # (the buoy's name: anybody's)
    host = (urlsplit(address).hostname or "").lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return None
    labels = host.split(".")
    if len(labels) < 2:
        return host or None
    base = ".".join(labels[-2:])
    return ".".join(labels[-3:]) if base in SHARED_NAMES and len(labels) > 2 else base


async def _network(server: OpenServer) -> str | None:
    """The network a server is on: by its address, or reached through a buoy, by the
    group the buoy puts it in (none: it can't be told)."""
    if not buoy.is_buoy(server.address):
        return await network_of(server.address)
    if open_network.trial():
        return server.key_id  # (a trial's servers connect from one machine)
    return f"buoy:{server.buoy_group}" if server.buoy_group else None


async def unrelated(servers: Iterable[OpenServer]) -> dict[str, str | None]:
    """Which of these servers can count as unrelated, for agreement: key → a group. Servers
    are one group when they're on the same network (`network_of`, or the buoy's group for
    one reached through a buoy) or under the same name
    (`site_of`), and so are servers linked through a third (same network as one, same name
    as another). None: a server whose network can't be told, which counts for nothing.

    It's what this server can see for itself. Servers run by one person from different
    networks under different names look unrelated here: what holds those back is that each
    must earn standing by itself, over weeks, and loses it for all at the first mismatch."""
    found = list(servers)
    net = {s.key_id: await _network(s) for s in found}
    if open_network.trial():
        return net  # (a trial's servers are told apart by their ports alone)
    group = {s.key_id: s.key_id for s in found}

    def top(key: str) -> str:
        while group[key] != key:
            group[key] = group[group[key]]
            key = group[key]
        return key

    seen: dict[tuple[str, str], str] = {}
    for s in found:
        for mark in (("net", net[s.key_id]), ("site", site_of(s.address))):
            if mark[1] is None:
                continue
            first = seen.setdefault((mark[0], mark[1]), s.key_id)
            group[top(s.key_id)] = top(first)
    return {s.key_id: top(s.key_id) if net[s.key_id] is not None else None for s in found}


async def agree(db: AsyncSession, now: dt.datetime | None = None) -> int:
    """Work out what servers with standing agree on: an answer three of them, on unrelated
    networks, give alike; established when five do and each answer has been held here a
    month. Doubted answers don't count. Returns how many answers' standing changed. The
    caller commits."""
    now = now or utcnow()
    servers = {
        s.key_id: s
        for s in await db.scalars(select(OpenServer).where(OpenServer.stopped_at.is_(None)))
        if has_standing(s, now)
    }
    by_key: dict[str, list[OpenClaim]] = {}
    if len(servers) >= AGREE:
        for claim in await db.scalars(
            select(OpenClaim)
            .where(OpenClaim.server.in_(list(servers)), OpenClaim.doubted_at.is_(None))
            .order_by(OpenClaim.key, OpenClaim.server)
        ):
            by_key.setdefault(claim.key, []).append(claim)
    nets: dict[str, str | None] = {}
    agreed: dict[str, tuple[OpenClaim, list[str], str]] = {}
    long_ago = now - dt.timedelta(days=ESTABLISH_DAYS)
    for key, given in by_key.items():
        if len(given) < AGREE:
            continue
        # Servers with standing that give different answers: nothing is agreed about it,
        # whichever side is bigger. This server asks the source itself, as it would have.
        if any(
            metadata.DIFFERENT
            in (
                metadata.compare(key, c.value, given[0].value),
                metadata.compare(key, given[0].value, c.value),
            )
            for c in given[1:]
        ):
            continue
        for one in given:
            alike = [
                c
                for c in given
                if metadata.compare(key, c.value, one.value) == metadata.SAME
                and metadata.compare(key, one.value, c.value) == metadata.SAME
            ]
            if len(alike) < AGREE:
                continue
            apart: dict[str, OpenClaim] = {}
            for c in sorted(alike, key=lambda c: (c.got_at, c.server)):
                if c.server not in nets:
                    nets.update(await unrelated(servers.values()))
                if (net := nets[c.server]) is not None:
                    apart.setdefault(net, c)  # (a network's longest-held answer)
            if len(apart) >= AGREE:
                aged = sum(1 for c in apart.values() if c.got_at <= long_ago)
                level = ESTABLISHED if aged >= ESTABLISH else AGREED
                agreed[key] = (one, sorted(c.server for c in apart.values()), level)
                break
    had = {row.key: row for row in await db.scalars(select(AgreedClaim))}
    changed = 0
    for key, row in had.items():
        if key not in agreed:
            await db.delete(row)
            changed += 1
    for key, (one, who, level) in agreed.items():
        row_ = had.get(key)
        if row_ is None:
            db.add(
                AgreedClaim(
                    key=key, value=one.value, fetched_at=one.fetched_at, agreed_at=now,
                    servers=who, level=level,
                )
            )  # fmt: skip
            changed += 1
        elif row_.value != one.value or row_.servers != who or row_.level != level:
            row_.value, row_.fetched_at, row_.servers = one.value, one.fetched_at, who
            row_.level = level
            changed += 1
    await db.flush()
    return changed


# --- doubts --------------------------------------------------------------------------------


class _Doubt(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str = Field(pattern=claims.KEY.pattern)
    maker: str = Field(pattern=KEY_ID.pattern)


async def doubts_to_tell(db: AsyncSession, now: dt.datetime | None = None) -> list[dict[str, str]]:
    """The mismatches this server's own checks found lately: the key, whose answer it was
    and the pack it came in. The newest first. Only ever first-hand: a doubt heard isn't
    passed on."""
    now = now or utcnow()
    since = (now - dt.timedelta(days=DOUBT_DAYS)).isoformat()
    found: list[tuple[str, str, str, str]] = []
    for server in await db.scalars(select(OpenServer).where(OpenServer.mismatches > 0)):
        for one in server.evidence or []:
            at, key = str(one.get("at") or ""), str(one.get("key") or "")
            pack = str(one.get("pack") or "")
            if at >= since and claims.KEY.match(key):
                found.append((at, key, server.key_id, pack))
    found.sort(reverse=True)
    # (With the pack the answer came in, kept as evidence: a server holding another answer
    # of the maker's to the same lookup can ask for it, and may find proof: proofs.heard.)
    return [
        {"key": key, "maker": maker, **({"pack": pack} if len(pack) == 64 else {})}
        for _, key, maker, pack in found[:DOUBTS]
    ]


async def doubted(db: AsyncSession, teller: OpenServer, told: list[Any]) -> int:
    """Doubts a server told of at a meeting. From one with standing they're acted on, not
    believed: the answers named count for nothing until this server's own check, which
    comes first. Returns how many answers that is. The caller commits."""
    if not told or not has_standing(teller):
        return 0
    now = utcnow()
    marked = 0
    for said in told[:DOUBTS]:
        try:
            doubt = _Doubt.model_validate(said)
        except ValidationError:
            continue
        row = await db.scalar(
            select(OpenClaim).where(
                OpenClaim.key == doubt.key,
                OpenClaim.server == doubt.maker,
                OpenClaim.doubted_at.is_(None),
            )
        )
        if row is not None:
            row.doubted_at = now
            marked += 1
    return marked


async def check(
    db: AsyncSession,
    http: httpx.AsyncClient,
    limit: int = CHECKS,
    rng: random.Random | None = None,
) -> tuple[int, list[str]]:
    """Ask the source about a few of each server's answers: how many were asked, and the
    servers stopped. Stops early when MusicBrainz is busy (tried next run). Commits."""
    rng = rng or random.Random()  # noqa: S311 (which answers to check, not a secret)
    now = utcnow()
    today = now.date()
    done = 0
    stopped = await settle(db)
    await db.commit()
    # What another server cast doubt on comes first, and isn't part of anyone's few a day.
    doubtful = list(
        await db.scalars(
            select(OpenClaim.key)
            .where(OpenClaim.doubted_at.is_not(None))
            .group_by(OpenClaim.key)
            .order_by(func.min(OpenClaim.doubted_at))
            .limit(min(DOUBT_CHECKS, limit))
        )
    )
    for key in doubtful:
        if done:
            await asyncio.sleep(PAUSE)
        try:
            found, raw = await claims.fetch(http, key)
        except musicbrainz.MusicBrainzError as exc:
            log.info("Checking the open network's answers paused: %s", exc)
            return done, stopped
        await metadata.own_answer(db, key, found, raw, now)
        done += 1
        stopped += await judge(db, key, found, now)
        await db.commit()
    with_answers = select(OpenClaim.server).distinct()
    ids = list(
        await db.scalars(
            select(OpenServer.key_id)
            .where(OpenServer.stopped_at.is_(None), OpenServer.key_id.in_(with_answers))
            .order_by(OpenServer.key_id)
        )
    )
    rng.shuffle(ids)
    busy = False
    while ids and done < limit and not busy:
        # One of each server's at a time, in turn, so no server's checks crowd out another's.
        again: list[str] = []
        for key_id in ids:
            if done >= limit:
                break
            server = await db.get(OpenServer, key_id)
            if server is None or server.stopped_at is not None:
                continue
            if server.check_day != today:
                server.check_day, server.checks_that_day = today, 0
            if server.checks_that_day >= A_DAY:
                continue
            keys_ = list(
                await db.scalars(
                    select(OpenClaim.key).where(OpenClaim.server == key_id).order_by(OpenClaim.key)
                )
            )
            if not keys_:
                continue
            key = rng.choice(keys_)
            if done:
                await asyncio.sleep(PAUSE)
            try:
                found, raw = await claims.fetch(http, key)
            except musicbrainz.MusicBrainzError as exc:
                log.info("Checking the open network's answers paused: %s", exc)
                busy = True
                break
            await metadata.own_answer(db, key, found, raw, now)
            server.checks_that_day += 1
            done += 1
            stopped += await judge(db, key, found, now)
            await db.commit()
            again.append(key_id)
        ids = again
    await db.commit()
    return done, stopped
