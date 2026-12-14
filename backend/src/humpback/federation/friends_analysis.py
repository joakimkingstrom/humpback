"""The sound analysis between paired servers: what one server's analyser worked out about
its own music, given to the servers it's paired with for the recordings they hold too.

Sharing a library brings the analysis of the tracks shared (humpback.federation.analysis).
This needs nothing shared: it goes by recording (its MusicBrainz ID), as the open
network's does (humpback.federation.open_analysis), whose rows, numbers file and checks
it uses. Only the paired server's word goes into what's kept: nothing here is passed on.

- **Giving** (to each paired server, until an admin turns it off for that one): a summary
  of the recordings this server's own analyser has heard (a Bloom filter, as for
  metadata: humpback.federation.metadata.summarise), with the version and models of its
  analysis. Asked for some of them, a **pack** of their analysis, as one text it signs
  (`SIGNS`). Only its own analyser's work, never what it was given.
- **Taking** (off until an admin turns it on for a paired server): every hour, the
  recordings this server holds that nothing has analysed yet and the summary may hold,
  asked for a page at a time. What comes is believed at once (an admin chose to trust
  the server) when it was made by the version and models this server goes by. A server
  with no analysis of its own goes by the first it's given, as with the open network.
- **Checked** once this server's own analyser has heard the track, as the open network's
  is (open_analysis.check). Numbers that aren't the track's count against the paired
  server; when too many don't match, what it gave is taken out and nothing more is taken
  from it until an admin turns it on again.
- **Taken out** whole when taking is turned off, or the pairing ends.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import json
import logging
from pathlib import Path
from typing import Annotated, Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.db.instance import put_instance_value
from humpback.db.models import Library, Peer, PeerExchange
from humpback.db.models.base import utcnow
from humpback.federation import friends, metadata, open_analysis, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

SIGNS = b"humpback-analysis:"  # what a pack's signature is over, before the pack
SUMMARY_PATH = "/federation/analysis/summary"
RECORDINGS_PATH = "/federation/analysis/recordings"
KINDS = open_analysis.KINDS
PAGE = open_analysis.PAGE  # recordings to a pack
PAGES = 30  # packs asked of one paired server an hour
MOST_PACK = 8_000_000  # characters of a pack, at most
AGAIN_DAYS = open_analysis.AGAIN_DAYS  # before what a summary may hold is asked for again
_Mbid = Annotated[str, StringConstraints(pattern=open_analysis._MBID)]


class NotGiven(Exception):
    """This server gives its analysis to that one no more (an admin turned it off)."""


# --- giving ---------------------------------------------------------------------------------


async def _held(db: AsyncSession, data_dir: Path) -> tuple[Library, int, dict[str, str]] | None:
    """What this server has to give: its music folder, the version of its own analysis and
    the model of each kind. None: its analyser hasn't analysed anything."""
    own = await own_library.find(db)
    if own is None or not await open_analysis.has_own(db, own):
        return None
    version, models = await open_analysis.ours(db, data_dir, own)
    if not version or KINDS[0] not in models:
        return None
    return own, version, models


def _version(version: int, models: dict[str, str], mbids: list[str]) -> str:
    return hashlib.sha256(json.dumps([version, sorted(models.items()), mbids]).encode()).hexdigest()


NOTHING = _version(0, {}, [])


async def summary(
    db: AsyncSession, data_dir: Path, asker: Peer, known: str | None
) -> dict[str, Any]:
    """This server's summary for a paired server: the recordings its own analyser has heard
    (`known`: the version the asker has already, when nothing has changed since), and the
    version and models of its analysis. Nothing in it when giving to that server is off."""
    held = (
        await _held(db, data_dir) if await friends.gives(db, asker.id, friends.ANALYSIS) else None
    )
    if held is None:
        return {"version": NOTHING, "same": known == NOTHING, "count": 0, "analysis": None}
    own, version, models = held
    analysed = open_analysis._own_analysed(own).subquery()
    mbids = sorted(str(mbid) for mbid in await db.scalars(select(analysed.c.mbid)))
    now = _version(version, models, mbids)
    out: dict[str, Any] = {
        "version": now,
        "same": known == now,
        "analysis": {"version": version, "models": models},
    }
    if known == now:
        return out
    return out | {
        "count": len(mbids),
        "hashes": metadata.HASHES,
        "bits": base64.b64encode(metadata.summarise(mbids)).decode(),
    }


class _Want(BaseModel):
    model_config = ConfigDict(extra="ignore")
    want: list[_Mbid] = Field(max_length=PAGE)
    models: dict[str, Annotated[str, StringConstraints(max_length=200)]] = Field(
        default_factory=dict, max_length=8
    )


async def pack(
    db: AsyncSession, me: OurKey, data_dir: Path, asker: Peer, body: bytes
) -> dict[str, Any]:
    """A signed pack of this server's own analysis of the recordings a paired server asked
    for (those it has), with the numbers of the models the asker goes by. ValueError: not
    such a request; NotGiven: giving to that server is off, or there's nothing to give."""
    try:
        asked = _Want.model_validate_json(body)
    except ValidationError as exc:
        raise ValueError("not a list of recordings") from exc
    if not await friends.gives(db, asker.id, friends.ANALYSIS):
        raise NotGiven
    held = await _held(db, data_dir)
    if held is None:
        raise NotGiven
    own, version, models = held
    items = await open_analysis.analysis_of(db, data_dir, own, models, asked.want, asked.models)
    text = json.dumps(
        {
            "from": me.id,
            "made": utcnow().isoformat(),
            "version": version,
            "models": models,
            "items": items,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return {"pack": text, "signature": signing.b64(me.private.sign(SIGNS + text.encode()))}


# --- taking ---------------------------------------------------------------------------------


class _Way(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: int = Field(ge=1, le=1_000_000)
    models: dict[str, Annotated[str, StringConstraints(max_length=200)]] = Field(max_length=8)


class _SummaryIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: str = Field(pattern=r"^[0-9a-f]{64}$")
    same: bool = False
    count: int = Field(default=0, ge=0, le=100_000_000)
    hashes: int = Field(default=0, ge=0, le=32)
    bits: str = Field(default="", max_length=metadata.MOST_SUMMARY * 2)
    analysis: _Way | None = None


class _PackIn(open_analysis._Given):
    signer: str = Field(alias="from", max_length=64)
    made: str = Field(max_length=40)


async def _summary(http: httpx.AsyncClient, me: OurKey, peer: Peer, row: PeerExchange) -> bool:
    """The paired server's summary, fetched again when it has changed. Whether it had."""
    query = f"known={row.summary_version}" if row.summary_version and row.summary else ""
    unreadable = PairingError(f"{peer.name} gave a summary of its analysis that can't be read.")
    try:
        got = _SummaryIn.model_validate(
            await metadata._ask(http, me, peer, SUMMARY_PATH, query=query)
        )
        bits = base64.b64decode(got.bits, validate=True)
    except (ValidationError, binascii.Error) as exc:
        raise unreadable from exc
    way = got.analysis.model_dump() if got.analysis is not None else None
    if got.same and row.summary:
        row.said = {**(row.said or {}), "analysis": way}
        return False
    if len(bits) > metadata.MOST_SUMMARY or (got.count and (not bits or got.hashes < 1)):
        raise unreadable
    row.summary, row.summary_hashes, row.summary_version = bits or None, got.hashes, got.version
    row.said = {"count": got.count if way else 0, "analysis": way}
    return True


def _read_pack(peer: Peer, answer: Any) -> _PackIn:
    """A pack as a paired server gave it, once the signature is the server's own and it
    reads as it should. Raises PairingError otherwise."""
    unreadable = PairingError(f"{peer.name} gave analysis that can't be read.")
    if not isinstance(answer, dict):
        raise unreadable
    body, signature = answer.get("pack"), answer.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > MOST_PACK:
        raise unreadable
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(peer.public_key))
        public.verify(signing.unb64(signature), SIGNS + body.encode())
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} gave analysis it hadn't signed.") from exc
    try:
        read = _PackIn.model_validate_json(body)
    except ValidationError as exc:
        raise unreadable from exc
    if read.signer != peer.key_id:
        raise unreadable
    return read


def _due(asked: dict[str, Any], bucket: int, again: dt.datetime) -> bool:
    had = asked.get(f"a{bucket}")
    try:
        return had is None or dt.datetime.fromisoformat(str(had)) < again
    except ValueError:
        return True


async def take(
    db: AsyncSession, http: httpx.AsyncClient, data_dir: Path, me: OurKey, peer: Peer
) -> int:
    """Ask a paired server for the analysis of the recordings this server holds and nothing
    has analysed yet, those its summary may hold. Returns how many tracks got one. A
    problem is kept on the pairing's state, and what came before it stays. Commits."""
    row = await friends.state(db, peer.id, friends.ANALYSIS)
    own = await own_library.find(db)
    if not row.take or row.stopped_at is not None or own is None:
        return 0
    peer_id, name = peer.id, peer.name
    kept = 0
    try:
        changed = await _summary(http, me, peer, row)
        way = (row.said or {}).get("analysis")
        version, models = await open_analysis.ours(db, data_dir, own)
        first = KINDS[0]
        if not way or not row.summary or first not in way["models"]:
            row.problem = None
            row.to_ask, row.looked_at = 0, utcnow()
            await db.commit()
            return 0
        if version and (way["version"] != version or way["models"][first] != models.get(first)):
            row.problem = (
                f"{name} analyses its music another way than this server (another version or "
                "model), so its analysis can't be used here."
            )
            await db.commit()
            return 0
        want = await open_analysis.wanted(db, own)
        now = utcnow()
        again = now - dt.timedelta(days=AGAIN_DAYS)
        asked: dict[str, Any] = {} if changed else dict(row.asked or {})
        summary_bits, hashes = row.summary, row.summary_hashes
        maybe = sorted(
            (
                (open_analysis.bucket(mbid), mbid)
                for mbid in want
                if metadata.may_hold(summary_bits, hashes, mbid)
            ),
        )
        maybe = [(b, mbid) for b, mbid in maybe if _due(asked, b, again)]
        going_by = {kind: models[kind] for kind in KINDS if kind in models} if version else {}
        sent = 0
        for start in range(0, min(len(maybe), PAGES * PAGE), PAGE):
            part = [mbid for _, mbid in maybe[start : start + PAGE]]
            answer = await metadata._ask(
                http,
                me,
                peer,
                RECORDINGS_PATH,
                body=json.dumps({"want": part, "models": going_by}).encode(),
            )
            given = _read_pack(peer, answer)
            if version and (given.version != version or given.models.get(first) != going_by[first]):
                break  # (it has analysed again since its summary: the next run sees)
            await open_analysis._keep(
                db, data_dir, own, friends.giver(peer_id), given, set(part), want, going_by
            )
            kept += await open_analysis.agree(db, data_dir, own)
            sent = start + len(part)
            if not version:
                # Nothing of our own to go by: this server's way of analysing is ours from now.
                version = given.version
                going_by = {kind: given.models[kind] for kind in KINDS if kind in given.models}
                await put_instance_value(
                    db, open_analysis.ADOPTED_KEY, {"version": version, "models": going_by}
                )
            await db.commit()
        # (A bucket all of which was asked for isn't asked for again for a while, unless
        # the summary changes: what it may hold and didn't give, it doesn't have.)
        left = {b for b, _ in maybe[sent:]}
        for b in {b for b, _ in maybe[:sent]} - left:
            asked[f"a{b}"] = now.isoformat()
        row = await friends.state(db, peer_id, friends.ANALYSIS)
        row.asked = asked
        if kept:
            row.taken += kept
            row.taken_at = utcnow()
        row.problem = None
        row.to_ask, row.looked_at = len(maybe) - sent, utcnow()
    except PairingError as exc:
        await db.rollback()
        row = await friends.state(db, peer_id, friends.ANALYSIS)
        row.problem = str(exc)
        if kept:  # (what came before the problem stays)
            row.taken += kept
            row.taken_at = utcnow()
        log.info("Analysis from %s: %s", name, exc)
    await db.commit()
    return kept
