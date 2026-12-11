"""Pairing with another server, asking things of it, and believing what it asks.

Pairing: this server's admin makes a link (`invite`), the other's pastes it in (`redeem`
there, which calls `accept` here). The link is `<our address>/pair/<token>.<our key id>`.
The redeeming server reads our key from /.well-known/humpback and only goes on if it's the
key the link names, then sends its own name, address and key, signed with that key. We never
have to reach it for that, so a server without an address of its own can pair with one that
has one.

After that, `ask` signs what we send a peer, and `heard` checks what one sends us: the key id
must be a pairing's, the signature that key's, the nonce new, and the pairing within its
limit. Revoking is deleting the row (`forget`), after telling the other side if it answers.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import random
import re
import secrets
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__
from humpback.config import Settings
from humpback.db.models import Peer, PeerGrant, PeerInvite, PeerNonce
from humpback.db.models.base import utcnow
from humpback.federation import keys, rounds, signing
from humpback.federation.keys import OurKey
from humpback.federation.signing import BadSignature, b64, key_id, unb64
from humpback.security.crypto import TokenCipher

log = logging.getLogger(__name__)

VALID_DAYS = 7
WELL_KNOWN = "/.well-known/humpback"
LINK = re.compile(
    r"^(https?://[^\s/?#]+(?:/[^\s?#]*?)?)/pair/([A-Za-z0-9_-]{20,80})\.([0-9a-f]{32})$"
)
TIMEOUT = 15.0
# A peer whose small answers take this long, on average lately, is slow to reach.
SLOW_MS = 1500
SMALL_ANSWER = 20_000  # bytes: answers up to this size are timed
SUPPORTS = ["pairing", "hello", "key-change"]


class PairingError(Exception):
    """Pairing, or asking a peer, didn't work: why, in words for the admin."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def address(value: str) -> str:
    """An address a server gave for itself, tidied; only http(s), with a host."""
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.query:
        raise PairingError("A server's address starts with https:// (or http://).")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"[:500]


async def described(db: AsyncSession, settings: Settings, cipher: TokenCipher) -> dict[str, Any]:
    """What this server says of itself to anyone (/.well-known/humpback)."""
    key = await keys.ours(db, cipher)
    return {
        "humpback": __version__,
        "name": await keys.name(db, settings),
        "address": settings.app_url,
        "key": b64(key.public),
        "key_id": key.id,
        "previous": key.previous,
        "supports": SUPPORTS,
    }


# --- invite links -----------------------------------------------------------------------


async def invite(
    db: AsyncSession, settings: Settings, cipher: TokenCipher, created_by: int, note: str | None
) -> tuple[PeerInvite, str]:
    """A new link, and the link itself (given once: only its token's hash is kept)."""
    token = secrets.token_urlsafe(32)
    row = PeerInvite(
        token_hash=_hash(token),
        note=(note or "").strip()[:120] or None,
        created_by=created_by,
        expires_at=utcnow() + dt.timedelta(days=VALID_DAYS),
    )
    db.add(row)
    await db.flush()
    key = await keys.ours(db, cipher)
    return row, f"{settings.app_url}/pair/{token}.{key.id}"


async def invites(db: AsyncSession) -> list[PeerInvite]:
    await db.execute(delete(PeerInvite).where(PeerInvite.expires_at < utcnow()))
    return list(await db.scalars(select(PeerInvite).order_by(PeerInvite.id)))


# --- the two ends of pairing ------------------------------------------------------------


def _checked(body: dict[str, Any]) -> tuple[str, str, bytes]:
    """(name, address, public key) from what a server says of itself."""
    try:
        public = unb64(str(body["key"]))
        name = str(body["name"]).strip()[:120]
        where = address(str(body["address"]))
    except (KeyError, BadSignature) as exc:
        raise PairingError("That isn't a Humpback server's answer.") from exc
    if len(public) != 32 or not name:
        raise PairingError("That isn't a Humpback server's answer.")
    return name, where, public


async def _keep(db: AsyncSession, name: str, where: str, public: bytes, *, invited: bool) -> Peer:
    known: Peer | None = await db.scalar(select(Peer).where(Peer.key_id == key_id(public)))
    if known is not None:  # paired before: the same pairing, as it's now described
        known.name, known.address = name, where
        return known
    peer = Peer(
        name=name, address=where, key_id=key_id(public), public_key=b64(public), invited=invited
    )
    db.add(peer)
    await db.flush()
    return peer


async def accept(
    db: AsyncSession, me: OurKey, signed: signing.Signed, body: dict[str, Any]
) -> Peer:
    """The inviting end: another server has come with one of our links. Its request is
    signed with the key it gives, so it has that key; the link's token is what lets it in.
    The caller commits."""
    name, where, public = _checked(body)
    if signed.signer != key_id(public):
        raise PairingError("Signed with another key than the one given.")
    try:
        signed.check(public)
    except BadSignature as exc:
        raise PairingError("The signature doesn't match the key given.") from exc
    if public == me.public:
        raise PairingError("That's this server itself.")
    used = await db.execute(
        delete(PeerInvite)
        .where(PeerInvite.token_hash == _hash(str(body.get("token") or "")))
        .where(PeerInvite.expires_at > utcnow())
        .returning(PeerInvite.id)
    )
    if used.first() is None:
        raise PairingError("That link has been used, taken away, or is more than a week old.")
    return await _keep(db, name, where, public, invited=True)


async def redeem(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, cipher: TokenCipher, link: str
) -> Peer:
    """The other end: pair with the server a link came from. The caller commits."""
    found = LINK.match(link.strip())
    if found is None:
        raise PairingError("That isn't a pairing link: it looks like https://…/pair/….")
    base, token, named = found[1], found[2], found[3]
    me = await keys.ours(db, cipher)
    if named == me.id:
        raise PairingError("That's this server's own link: it's for the other server to use.")
    try:
        got = await http.get(f"{base}{WELL_KNOWN}", timeout=TIMEOUT, follow_redirects=False)
        got.raise_for_status()
        theirs = got.json()
        name, _, public = _checked({**theirs, "address": base})
    except (httpx.HTTPError, ValueError) as exc:
        raise PairingError(
            f"{urlsplit(base).hostname} didn't answer as a Humpback server."
        ) from exc
    if key_id(public) != named:
        raise PairingError(
            "The server that answered has another key than the link names. Ask for a new link."
        )
    body = json.dumps(
        {
            "token": token,
            "name": await keys.name(db, settings),
            "address": settings.app_url,
            "key": b64(me.public),
        }
    ).encode()
    path = "/federation/pair"
    headers = signing.sign(me.private, me.id, method="POST", path=path, body=body, to=named)
    try:
        answer = await http.post(
            f"{base}{path}",
            content=body,
            headers={**headers, "content-type": "application/json"},
            timeout=TIMEOUT,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise PairingError(f"{name} couldn't be reached.") from exc
    if answer.status_code != 200:
        raise PairingError(_said(answer) or f"{name} refused the link.")
    peer = await _keep(db, name, base, public, invited=False)
    peer.last_reached_at = utcnow()
    return peer


def _said(answer: httpx.Response) -> str | None:
    try:
        detail = answer.json().get("detail")
    except ValueError, AttributeError:
        return None
    return str(detail)[:300] if isinstance(detail, str) else None


# --- asking a peer, and believing one -----------------------------------------------------


async def ask(
    http: httpx.AsyncClient,
    me: OurKey,
    peer: Peer,
    method: str,
    path: str,
    *,
    payload: dict[str, Any] | None = None,
    person: str | None = None,
) -> httpx.Response:
    """A signed request to a peer (`path` from its address, starting with /federation)."""
    body = json.dumps(payload).encode() if payload is not None else b""
    headers = signing.sign(
        me.private, me.id, method=method, path=path, body=body, to=peer.key_id, person=person
    )
    if body:
        headers["content-type"] = "application/json"
    began = time.monotonic()
    answer = await http.request(
        method,
        f"{peer.address}{path}",
        content=body or None,
        headers=headers,
        timeout=TIMEOUT,
        follow_redirects=False,
    )
    timed(peer, (time.monotonic() - began) * 1000, len(answer.content))
    told_to_wait(peer, answer)
    return answer


MOST_WAIT = 24 * 3600.0  # the longest a server is left alone because it said so


def waiting(peer: Peer, now: dt.datetime | None = None) -> bool:
    """Whether the peer asked to be left alone, and still is."""
    return peer.busy_until is not None and peer.busy_until > (now or utcnow())


def told_to_wait(peer: Peer, answer: httpx.Response) -> bool:
    """Note a peer's "busy, try again later" (a 429 or a 503): it isn't asked again for as
    long as it said (`Retry-After`, in seconds; a round when it didn't say) and a little
    more, so the servers it turned away don't all come back at once. Whether it said so.
    Saved with whatever the caller saves."""
    if answer.status_code not in (429, 503):
        return False
    try:
        asked = float(answer.headers.get("retry-after", ""))
    except ValueError:
        asked = float(rounds.ROUND)
    asked = min(max(asked, 1.0), MOST_WAIT)
    peer.busy_until = utcnow() + dt.timedelta(seconds=rounds.wait(asked, random.Random()))  # noqa: S311
    return True


def busy(peer: Peer) -> PairingError:
    """What to say instead of asking a peer that's being left alone."""
    return PairingError(f"{peer.name} is busy and asked to be left alone for a while.")


def timed(peer: Peer, took_ms: float, size: int) -> None:
    """Note how quickly a peer answered: a running average that leans on the latest few, and
    only of small answers (a big one's time says how much there was, not how far it is).
    Saved with whatever the caller saves."""
    if size > SMALL_ANSWER:
        return
    before = peer.reply_ms
    peer.reply_ms = round(took_ms if before is None else before * 0.7 + took_ms * 0.3)


def slow(peer: Peer) -> bool:
    """Whether the peer has been slow to answer lately."""
    return peer.reply_ms is not None and peer.reply_ms >= SLOW_MS


async def heard(
    db: AsyncSession,
    me: OurKey,
    *,
    method: str,
    path: str,
    query: str,
    body: bytes,
    headers: dict[str, str],
) -> tuple[Peer, str | None]:
    """Who a signed request is from (and for which of their people), or BadSignature. The
    nonce is used up, so the same request isn't believed again. The caller commits."""
    signed = signing.read(
        method=method, path=path, query=query, body=body, headers=headers, me=me.id
    )
    peer: Peer | None = await db.scalar(select(Peer).where(Peer.key_id == signed.signer))
    if peer is None:
        raise BadSignature("not a server this one is paired with")
    signed.check(unb64(peer.public_key))
    now = utcnow()
    await db.execute(
        delete(PeerNonce).where(PeerNonce.seen_at < now - dt.timedelta(seconds=4 * signing.WINDOW))
    )
    new = await db.execute(
        insert(PeerNonce)
        .values(peer_id=peer.id, nonce=signed.nonce)
        .on_conflict_do_nothing()
        .returning(PeerNonce.nonce)
    )
    if new.first() is None:
        raise BadSignature("seen before")
    peer.last_heard_at = now
    return peer, signed.person


async def greet(http: httpx.AsyncClient, me: OurKey, peer: Peer) -> dict[str, Any]:
    """Ask a peer whether it still knows us. Its answer, or PairingError saying why not."""
    try:
        got = await ask(http, me, peer, "GET", "/federation/hello")
    except httpx.HTTPError as exc:
        raise PairingError(f"{peer.name} couldn't be reached.") from exc
    if got.status_code == 401:
        raise PairingError(
            f"{peer.name} no longer accepts this server: the pairing was ended there."
        )
    if got.status_code != 200:
        raise PairingError(_said(got) or f"{peer.name} answered {got.status_code}.")
    peer.last_reached_at = utcnow()
    answer: dict[str, Any] = got.json()
    return answer


async def forget(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> bool:
    """End a pairing: nothing it signs is believed from now on. The other side is told, if
    it answers (returns whether it did); ours ends either way. The caller commits."""
    told = False
    try:
        told = (await ask(http, me, peer, "DELETE", "/federation/pairing")).status_code == 204
    except httpx.HTTPError:
        log.info("%s wasn't reached to be told the pairing has ended", peer.name)
    await db.delete(peer)
    return told


async def announce(http: httpx.AsyncClient, old: OurKey, new: OurKey, peer: Peer) -> bool:
    """Tell a peer our key has changed, signed with the one it knows."""
    assert new.previous is not None
    try:
        got = await ask(
            http,
            old,
            peer,
            "POST",
            "/federation/key",
            payload={"key": b64(new.public), "proof": new.previous["proof"]},
        )
    except httpx.HTTPError:
        return False
    return got.status_code == 204


def rekey(peer: Peer, new_public: bytes, proof: str) -> bool:
    """A peer's new key, taken if the key we have for it signed it."""
    if len(new_public) != 32 or not keys.follows(unb64(peer.public_key), new_public, proof):
        return False
    peer.key_id, peer.public_key = key_id(new_public), b64(new_public)
    peer.key_changed_at = utcnow()
    return True


async def catch_up(db: AsyncSession, http: httpx.AsyncClient, peer: Peer) -> bool:
    """Read a peer's key again from its address: for one whose change of key we missed.
    True when its key is (now) the one it publishes."""
    try:
        got = await http.get(f"{peer.address}{WELL_KNOWN}", timeout=TIMEOUT, follow_redirects=False)
        got.raise_for_status()
        theirs = got.json()
        public = unb64(str(theirs["key"]))
    except (httpx.HTTPError, ValueError, KeyError, BadSignature) as exc:
        raise PairingError(f"{peer.name} couldn't be reached.") from exc
    if key_id(public) == peer.key_id:
        return True
    previous = theirs.get("previous") or {}
    if previous.get("key_id") != peer.key_id:
        return False
    return rekey(peer, public, str(previous.get("proof") or ""))


async def grants(db: AsyncSession, peer_id: int, person: str | None = None) -> list[PeerGrant]:
    query = select(PeerGrant).where(PeerGrant.peer_id == peer_id)
    if person is not None:
        query = query.where(PeerGrant.person == person)
    return list(await db.scalars(query.order_by(PeerGrant.person, PeerGrant.what)))
