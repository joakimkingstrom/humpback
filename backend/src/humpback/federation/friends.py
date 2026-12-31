"""What paired servers give each other besides their libraries and metadata, a kind at a
time (KINDS). For each pairing and each kind: whether this server takes it from that one
(off until an admin turns it on), whether it gives it to that one (on until an admin turns
it off), what that server says it has, and how what it gave has checked out here.

The kinds: the sound analysis (humpback.federation.friends_analysis); what no source can
be asked about: similar artists, styles, moods and popularity
(humpback.federation.friends_words); what sources have written about artists and albums
and how they rate albums (humpback.federation.friends_texts); what listeners taught the
dials (humpback.federation.friends_dials); the gigs people share
(humpback.federation.friends_gigs); the figures and the map
(humpback.federation.friends_figures); the artists' header pictures and logos chosen
(humpback.federation.friends_pictures); and album covers, the pictures themselves
(humpback.federation.friends_artwork). Similar artists and texts go by keys: a
summary of those a server gives, then signed packs of the ones asked for
(`keys_summary`, `fetch_summary`, `signed_pack`, `read_pack`).

What a paired server gave is kept under `giver(peer_id)`, where the open network's is
kept under the giving server's key: so it outlasts the paired server changing its key,
and can't be mistaken for anything a server of the open network gave. It's taken out
when taking is turned off, when too much of it turned out wrong, and when the pairing
ends (`forget_all`).
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import NetworkAnalysis, Peer, PeerExchange
from humpback.db.models.base import utcnow
from humpback.federation import metadata, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

ANALYSIS = "analysis"
SAID = "said"  # similar artists, styles, moods and popularity
TEXTS = "texts"  # biographies, reviews and albums' ratings
DIALS = "dials"  # what listeners taught the dials
GIGS = "gigs"  # the gigs people share
FIGURES = "figures"  # the network's figures and its map
PICTURES = "pictures"  # the artists' header pictures and logos chosen
ARTWORK = "artwork"  # album covers chosen from sources: the pictures themselves
KINDS = (ANALYSIS, SAID, TEXTS, DIALS, GIGS, FIGURES, PICTURES, ARTWORK)
GIVER = "peer:"
STOP_AT = metadata.STOP_AT  # mismatches before a server can be stopped...
STOP_SHARE = metadata.STOP_SHARE  # ...when they're more than this share of what was checked
MOST_EVIDENCE = metadata.MOST_EVIDENCE
MOST_PACK = 8_000_000  # characters of a pack, at most
# What turned out wrong, for the problem shown when taking stops.
WRONG = {
    ANALYSIS: "tracks checked weren't what it said they sound like",
    TEXTS: "texts held up against the source weren't what the source has",
}


def giver(peer_id: int) -> str:
    """What a paired server's gifts are kept under."""
    return f"{GIVER}{peer_id}"


def peer_of(given_by: str) -> int | None:
    """The paired server whose gift was kept under `given_by` (None: a server of the open
    network's)."""
    if not given_by.startswith(GIVER):
        return None
    try:
        return int(given_by[len(GIVER) :])
    except ValueError:
        return None


async def state(db: AsyncSession, peer_id: int, kind: str) -> PeerExchange:
    row = await db.get(PeerExchange, (peer_id, kind))
    if row is None:
        row = PeerExchange(
            peer_id=peer_id, kind=kind, take=False, give=True, said={}, asked={}, evidence=[]
        )
        db.add(row)
        await db.flush()
    return row


async def gives(db: AsyncSession, peer_id: int, kind: str) -> bool:
    """Whether this server gives a kind to a paired server: yes, unless an admin said no."""
    row = await db.get(PeerExchange, (peer_id, kind))
    return row is None or row.give


async def taking(db: AsyncSession, kind: str) -> list[int]:
    """The paired servers more of a kind is taken from: turned on, and not stopped."""
    return list(
        await db.scalars(
            select(PeerExchange.peer_id).where(
                PeerExchange.kind == kind,
                PeerExchange.take.is_(True),
                PeerExchange.stopped_at.is_(None),
            )
        )
    )


async def trusted(db: AsyncSession, kind: str, given_by: set[str]) -> set[str]:
    """Of those gifts were kept under, the paired servers a kind is taken from now."""
    wanted = {peer for one in given_by if (peer := peer_of(one)) is not None}
    if not wanted:
        return set()
    return {
        giver(peer_id)
        for peer_id in await db.scalars(
            select(PeerExchange.peer_id).where(
                PeerExchange.kind == kind,
                PeerExchange.peer_id.in_(wanted),
                PeerExchange.take.is_(True),
                PeerExchange.stopped_at.is_(None),
            )
        )
    }


async def forget(db: AsyncSession, data_dir: Path, peer_id: int, kind: str) -> int:
    """Take out what a paired server gave of a kind. Returns how much went."""
    if kind == ANALYSIS:
        from humpback.federation import open_analysis

        return await open_analysis.forget(db, data_dir, giver(peer_id))
    if kind == SAID:
        from humpback.federation import friends_words

        return await friends_words.forget(db, peer_id)
    if kind == TEXTS:
        from humpback.federation import friends_texts

        return await friends_texts.forget(db, peer_id)
    if kind == PICTURES:
        from humpback.config import get_settings
        from humpback.federation import friends_pictures

        return await friends_pictures.forget(db, get_settings(), peer_id)
    if kind == ARTWORK:
        from humpback.federation import friends_artwork

        return await friends_artwork.forget(db, peer_id)
    return 0


async def forget_all(db: AsyncSession, data_dir: Path, peer_id: int) -> None:
    """The pairing has ended: everything the server gave goes. (Its rows here go with the
    pairing.) The caller commits."""
    for kind in KINDS:
        await forget(db, data_dir, peer_id, kind)


async def set_switches(
    db: AsyncSession,
    data_dir: Path,
    peer_id: int,
    kind: str,
    *,
    take: bool | None = None,
    give: bool | None = None,
) -> PeerExchange:
    """Take a kind from a paired server (a fresh start, also after it was stopped) or not
    (what it gave is taken out), and give it to that server or not. The caller commits."""
    row = await state(db, peer_id, kind)
    if take and (not row.take or row.stopped_at is not None):
        row.take, row.stopped_at, row.problem = True, None, None
        row.checked = row.mismatches = 0
        row.asked = {}
        row.looked_at = row.to_ask = None
    elif take is False:
        row.take = False
        row.taken, row.taken_at = 0, None
        row.looked_at = row.to_ask = None
        row.summary = row.summary_version = None
        row.said, row.asked = {}, {}
        await forget(db, data_dir, peer_id, kind)
    if give is not None:
        row.give = give
    return row


def found_wrong(row: PeerExchange, evidence: dict[str, Any], now: dt.datetime) -> bool:
    """Something a paired server gave turned out wrong (the caller has counted it as
    checked): a mismatch against it, kept as evidence, and nothing more taken from it when
    that's too many. Returns whether it was stopped: the caller then takes out what it
    gave (`forget`)."""
    row.mismatches += 1
    row.evidence = [{**evidence, "at": now.isoformat()}, *(row.evidence or [])][:MOST_EVIDENCE]
    if row.stopped_at is not None:
        return False
    if row.mismatches >= STOP_AT and row.mismatches > row.checked * STOP_SHARE:
        row.stopped_at = now
        wrong = WRONG.get(row.kind, "things checked were wrong")
        row.problem = (
            f"{row.mismatches} of the {row.checked} {wrong}. What it shared is removed, and "
            "nothing more is requested from it."
        )
        row.summary = row.summary_version = None
        row.asked = {}
        return True
    return False


async def held(db: AsyncSession, peer_id: int, kind: str) -> int:
    """How much of what a paired server gave of a kind is in use here now."""
    if kind == ANALYSIS:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(NetworkAnalysis)
                .where(NetworkAnalysis.key_id == giver(peer_id))
            )
            or 0
        )
    if kind == SAID:
        from humpback.federation import friends_words

        return await friends_words.filled(db, peer_id)
    if kind == TEXTS:
        from humpback.federation import friends_texts

        return await friends_texts.held(db, peer_id)
    if kind == DIALS:
        from humpback.federation import friends_dials

        return await friends_dials.held(db, peer_id)
    if kind == GIGS:
        from humpback.federation import friends_gigs

        return await friends_gigs.held(db, peer_id)
    if kind == FIGURES:
        from humpback.federation import friends_figures

        return await friends_figures.held(db, peer_id)
    if kind == PICTURES:
        from humpback.federation import friends_pictures

        return await friends_pictures.held(db, peer_id)
    if kind == ARTWORK:
        from humpback.federation import friends_artwork

        return await friends_artwork.held(db, peer_id)
    return 0


async def overview(db: AsyncSession, peer_id: int) -> list[dict[str, Any]]:
    """Each kind with a paired server: the switches, what it says it has, what of it is in
    use here, and how it has checked out."""
    rows = {
        row.kind: row
        for row in await db.scalars(select(PeerExchange).where(PeerExchange.peer_id == peer_id))
    }
    out = []
    for kind in KINDS:
        row = rows.get(kind)
        said = (row.said or {}) if row is not None else {}
        out.append(
            {
                "kind": kind,
                "take": bool(row is not None and row.take),
                "give": row is None or row.give,
                "offered": int(said.get("count") or 0),
                "held": await held(db, peer_id, kind),
                "taken_at": row.taken_at if row is not None else None,
                "checked": row.checked if row is not None else 0,
                "mismatches": row.mismatches if row is not None else 0,
                "stopped_at": row.stopped_at if row is not None else None,
                "problem": row.problem if row is not None else None,
                "looked_at": row.looked_at if row is not None else None,
                "to_ask": row.to_ask if row is not None else None,
            }
        )
    return out


# --- the kinds that go by keys: summaries and signed packs ----------------------------------


def keys_summary(items: dict[str, Any], known: str | None) -> dict[str, Any]:
    """A summary of the keys a server gives a paired server (a Bloom filter, as for metadata:
    humpback.federation.metadata.summarise), with a version that changes whenever anything
    given does (`items`: key → what changes with it). `known`: the version the asker has,
    when nothing has changed since."""
    text = json.dumps(sorted(items.items()), separators=(",", ":"))
    version = hashlib.sha256(text.encode()).hexdigest()
    if known == version:
        return {"version": version, "same": True}
    return {
        "version": version,
        "same": False,
        "count": len(items),
        "hashes": metadata.HASHES,
        "bits": base64.b64encode(metadata.summarise(sorted(items))).decode(),
    }


class SummaryIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: str = Field(pattern=r"^[0-9a-f]{64}$")
    same: bool = False
    count: int = Field(default=0, ge=0, le=100_000_000)
    hashes: int = Field(default=0, ge=0, le=32)
    bits: str = Field(default="", max_length=metadata.MOST_SUMMARY * 2)


async def fetch_summary(
    http: httpx.AsyncClient, me: OurKey, peer: Peer, row: PeerExchange, path: str
) -> bool:
    """A paired server's summary of a kind, fetched again when it has changed (kept on
    `row`). Whether it had. Raises PairingError when it can't be read."""
    query = f"known={row.summary_version}" if row.summary_version and row.summary else ""
    unreadable = PairingError(f"{peer.name} sent a summary that can't be read.")
    try:
        got = SummaryIn.model_validate(await metadata._ask(http, me, peer, path, query=query))
        bits = base64.b64decode(got.bits, validate=True)
    except (ValidationError, binascii.Error) as exc:
        raise unreadable from exc
    if got.same and row.summary:
        return False
    if len(bits) > metadata.MOST_SUMMARY or (got.count and (not bits or got.hashes < 1)):
        raise unreadable
    row.summary = bits if got.count else None
    row.summary_hashes, row.summary_version = got.hashes, got.version
    row.said = {"count": got.count}
    return True


def signed_pack(me: OurKey, signs: bytes, items: list[list[Any]]) -> dict[str, Any]:
    """A pack for a paired server: one text, signed over `signs` and the text."""
    text = json.dumps(
        {"from": me.id, "made": utcnow().isoformat(), "items": items},
        sort_keys=True,
        separators=(",", ":"),
    )
    return {"pack": text, "signature": signing.b64(me.private.sign(signs + text.encode()))}


class PackIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    signer: str = Field(alias="from", max_length=64)
    made: str = Field(max_length=40)
    items: list[tuple[str, Any]]


def read_pack[Pack: PackIn](peer: Peer, answer: Any, signs: bytes, model: type[Pack]) -> Pack:
    """A pack as a paired server gave it, once the signature is the server's own (over
    `signs` and the text) and it reads as `model`. Raises PairingError otherwise."""
    unreadable = PairingError(f"{peer.name} sent a pack that can't be read.")
    if not isinstance(answer, dict):
        raise unreadable
    body, signature = answer.get("pack"), answer.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > MOST_PACK:
        raise unreadable
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(peer.public_key))
        public.verify(signing.unb64(signature), signs + body.encode())
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} sent a pack it hadn't signed.") from exc
    try:
        read_ = model.model_validate_json(body)
    except ValidationError as exc:
        raise unreadable from exc
    if read_.signer != peer.key_id:
        raise unreadable
    return read_


def due(asked: dict[str, Any], name: str, again: dt.datetime) -> bool:
    """Whether a bucket (`name` in a PeerExchange's `asked`) is to be asked for again."""
    had = asked.get(name)
    try:
        return had is None or dt.datetime.fromisoformat(str(had)) < again
    except ValueError:
        return True
