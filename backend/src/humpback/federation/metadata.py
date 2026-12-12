"""Metadata between paired servers: what one looked up, the other needn't.

**Giving.** A server tells the servers it's paired with what it holds, as a summary (a Bloom
filter over its claims' keys: small, and it can say "maybe" or "no" for any key). Asked for
some of them, it answers with a **pack**: the claims, as one text it signs. Only what it
fetched from the source itself is given, never what another server passed on to it, so who
vouches for a claim is always the server that asked the source.

**Taking** is a switch for each pairing, off until an admin turns it on. Before asking the
source about a release, an artist's country or a band's members, a server looks in its
friends' summaries and asks them (`take`); so too for whose song a cover is, about the
library's recordings (by their MusicBrainz IDs) this server has no answer for. What comes
in is read strictly (known keys, the source's own address, sizes), kept with the pack it
came in, and then used by the owner's rules (humpback.take_in).

**Spot checks.** About one claim in a hundred is asked of the source as well (`check`). One
that doesn't match may be an honest edit at the source since, so it's only noted, and ten
more of that server's claims are checked. When mismatches keep coming, the server is
stopped: everything it gave is taken out, the signed packs with the mismatches are kept as
evidence, and nothing more is taken until an admin turns it on again.

**Passing on.** A server also gives what it took from others, once it has had it for as
many days as the asking server wants (`passed_days`, thirty unless changed; 0: never). The
pack goes on exactly as its maker signed it, with the maker's key: a key's id is made from
the key, so the pack proves who made it to a server that has never heard of its maker. The
giving server signs for since when it has had each pack (`VOUCHES`). Those days are the
point: they're the time the giving server's own spot checks had to catch it. What comes
this way counts as the giving server's from then on: it's used by the same rules, checked
at the same rate, and a mismatch counts against the server that passed it on.

**Purging.** Every claim keeps its server and its pack, so what one server gave can be taken
out whole (`purge`); this server then asks the source itself.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import datetime as dt
import hashlib
import json
import logging
import math
import random
import time
import unicodedata
from dataclasses import dataclass
from typing import Annotated, Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import delete, func, literal_column, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import claims, musicbrainz, own_library
from humpback.claims import (
    ALBUM_FIELDS,
    COUNTRY,
    COVER,
    FRIENDS,
    IDENTITY,
    MEMBERS,
    NEVER,
    ORIGINAL_ARTISTS,
    RELEASE,
)
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    Album,
    Artist,
    ArtistArea,
    BandMembers,
    Claim,
    ClaimPack,
    MetadataSuggestion,
    Peer,
    PeerMetadata,
    Track,
)
from humpback.federation import pairing, signing, totals
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

SIGNS = b"humpback-pack:"  # what a pack's signature is over, before the pack
VOUCHES = b"humpback-vouch:"  # and what a server signs for the packs it passes on
PASSED_KEY = "metadata_passed_days"
# How long a paired server must have had what it passes on: long enough for its checks, and
# its people, to have noticed something off.
PASSED_DAYS = 30
MOST_DAYS = 365
MOST_PASSED = 20  # packs passed on in one answer
HASHES = 7
BITS_A_KEY = 10  # about one wrong "maybe" in a hundred
MOST_SUMMARY = 4 * 1024 * 1024
PAGE = 200  # claims a pack
ONE_IN = 100  # how many claims to each one checked against the source
MORE = 10  # more of a server's claims checked after one didn't match
CHECKS = 30  # claims checked a run
STOP_AT = 3  # mismatches before a server can be stopped...
STOP_SHARE = 0.1  # ...when they're more than this share of what was checked
MOST_EVIDENCE = 20
PAUSE = 1.0


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


# --- the summary ---------------------------------------------------------------------------


def _places(key: str, bits: int, hashes: int) -> list[int]:
    digest = hashlib.sha256(key.encode()).digest()
    first = int.from_bytes(digest[:8], "big")
    step = int.from_bytes(digest[8:16], "big") | 1
    return [(first + i * step) % bits for i in range(hashes)]


def summarise(keys: list[str]) -> bytes:
    """A Bloom filter over the keys."""
    size = min(MOST_SUMMARY, max(64, math.ceil(len(keys) * BITS_A_KEY / 8)))
    out = bytearray(size)
    for key in keys:
        for place in _places(key, size * 8, HASHES):
            out[place // 8] |= 1 << (place % 8)
    return bytes(out)


def may_hold(summary: bytes, hashes: int, key: str) -> bool:
    """Whether a summary's server may hold a key (never "no" when it does)."""
    if not summary or hashes <= 0:
        return False
    bits = len(summary) * 8
    return all(summary[p // 8] & (1 << (p % 8)) for p in _places(key, bits, hashes))


# --- giving --------------------------------------------------------------------------------

_MEMBER = ("mbid", "name", "instruments", "begin", "end", "current", "founder")


async def passed_days(db: AsyncSession) -> int:
    """How many days a paired server must have had what it passes on from another server
    before it's taken here (0: what's passed on is never taken)."""
    kept = await get_instance_value(db, PASSED_KEY)
    days = kept.get("days") if isinstance(kept, dict) else None
    return days if isinstance(days, int) and 0 <= days <= MOST_DAYS else PASSED_DAYS


async def set_passed_days(db: AsyncSession, days: int) -> int:
    days = max(0, min(int(days), MOST_DAYS))
    await put_instance_value(db, PASSED_KEY, {"days": days})
    return days


async def drop_passed(db: AsyncSession, days: int) -> int:
    """Take out what was passed on and no longer would be: all of it when `days` is 0, else
    what the paired server hadn't had for that long when it gave it. How many claims went.
    (What they were put in for goes at the next going-through: humpback.take_in.)"""
    stale: Any = Claim.maker.is_not(None)
    if days > 0:
        # (When it came isn't kept on the claim: the pack's arrival here stands for it.)
        came = select(ClaimPack.received_at).where(ClaimPack.hash == Claim.pack).scalar_subquery()
        stale = stale & (Claim.held_since > came - dt.timedelta(days=days))
    gone = await db.execute(delete(Claim).where(stale))
    return int(getattr(gone, "rowcount", 0) or 0)


def _passable(me: str, asker: Peer, days: int) -> Any:
    """What this server may pass on to `asker`: claims it took from a server it still takes
    from, in a pack nothing was wrong with, that it has had for `days` days; not what the
    asker made or gave itself. To be joined: Claim, ClaimPack."""
    return (
        Claim.pack == ClaimPack.hash,
        Claim.peer_id.is_not(None),
        Claim.peer_id != asker.id,
        func.coalesce(Claim.spot, "") != "mismatch",
        ClaimPack.flagged.is_(False),
        ClaimPack.public_key.is_not(None),
        ClaimPack.key_id.not_in([me, asker.key_id]),
        ClaimPack.received_at <= utcnow() - dt.timedelta(days=days),
        Claim.peer_id.in_(
            select(PeerMetadata.peer_id).where(
                PeerMetadata.take.is_(True), PeerMetadata.stopped_at.is_(None)
            )
        ),
    )


async def held(
    db: AsyncSession, me: str = "", asker: Peer | None = None, days: int = 0
) -> list[str]:
    """The keys of what this server fetched from the source itself, and (for `asker`, when
    it wants them: `days`) of what it can pass on."""
    out = list(await db.scalars(select(Claim.key).where(Claim.peer_id.is_(None))))
    if asker is not None and days > 0:
        mine = set(out)
        passed = await db.scalars(
            select(Claim.key).select_from(Claim, ClaimPack).where(*_passable(me, asker, days))
        )
        out += sorted({key for key in passed if key not in mine})
    out += [
        f"{COUNTRY}/{key[5:]}"
        for key in await db.scalars(
            select(ArtistArea.key).where(
                ArtistArea.key.like("mbid:%"), ArtistArea.peer_id.is_(None)
            )
        )
    ]
    out += [
        f"{MEMBERS}/{mbid}"
        for mbid in await db.scalars(
            select(BandMembers.mbid).where(
                BandMembers.peer_id.is_(None), BandMembers.error.is_(None)
            )
        )
    ]
    return out


async def version(db: AsyncSession, me: str = "", asker: Peer | None = None, days: int = 0) -> str:
    """What changes when what this server holds (and can pass on to `asker`) does."""
    parts: list[Any] = []
    if asker is not None and days > 0:
        count, latest = (
            await db.execute(
                select(func.count(), func.max(ClaimPack.received_at))
                .select_from(Claim, ClaimPack)
                .where(*_passable(me, asker, days))
            )
        ).one()
        parts += [days, count, latest.isoformat() if latest else ""]
    for model, when, mine in (
        (Claim, Claim.fetched_at, Claim.peer_id.is_(None)),
        (ArtistArea, ArtistArea.checked_at, ArtistArea.peer_id.is_(None)),
        (BandMembers, BandMembers.checked_at, BandMembers.peer_id.is_(None)),
    ):
        count, latest = (
            await db.execute(select(func.count(), func.max(when)).select_from(model).where(mine))
        ).one()
        parts += [count, latest.isoformat() if latest else ""]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


async def summary(
    db: AsyncSession,
    known: str | None,
    me: str = "",
    asker: Peer | None = None,
    days: int = 0,
) -> dict[str, Any]:
    """This server's summary for a paired server (`known`: the version it has already;
    `days`: it also wants what this server has had from others for that long)."""
    now = await version(db, me, asker, days)
    if known == now:
        return {"version": now, "same": True}
    keys = await held(db, me, asker, days)
    return {
        "version": now,
        "same": False,
        "count": len(keys),
        "hashes": HASHES,
        "bits": base64.b64encode(summarise(keys)).decode(),
    }


async def _own(db: AsyncSession, keys: list[str]) -> list[dict[str, Any]]:
    """This server's own claims for the keys (those it has)."""
    by_kind: dict[str, list[str]] = {}
    for key in keys:
        if found := claims.KEY.match(key):
            by_kind.setdefault(found.group(1), []).append(found.group(2))
    out: list[dict[str, Any]] = []

    def claim(key: str, value: dict[str, Any], when: dt.datetime, raw: str | None) -> None:
        out.append(
            {
                "key": key,
                "value": value,
                "asked": claims.asked(key),
                "fetched": when.isoformat(),
                "raw": raw,
            }
        )

    for kind in (RELEASE, COVER):
        if mbids := by_kind.get(kind):
            for row in await db.scalars(
                select(Claim).where(
                    Claim.key.in_([f"{kind}/{m}" for m in mbids]), Claim.peer_id.is_(None)
                )
            ):
                claim(row.key, row.value, row.fetched_at, row.raw_hash)
    if mbids := by_kind.get(COUNTRY):
        for area in await db.scalars(
            select(ArtistArea).where(
                ArtistArea.key.in_([f"mbid:{m}" for m in mbids]), ArtistArea.peer_id.is_(None)
            )
        ):
            claim(f"{COUNTRY}/{area.key[5:]}", {"code": area.country_code}, area.checked_at, None)
    if mbids := by_kind.get(MEMBERS):
        for band in await db.scalars(
            select(BandMembers).where(
                BandMembers.mbid.in_(mbids),
                BandMembers.peer_id.is_(None),
                BandMembers.error.is_(None),
            )
        ):
            members = [{name: m.get(name) for name in _MEMBER} for m in band.members]
            claim(
                f"{MEMBERS}/{band.mbid}",
                {"group": band.is_group, "members": members},
                band.checked_at,
                None,
            )
    return out


async def _passed(
    db: AsyncSession, me: OurKey, asker: Peer, keys: list[str], days: int
) -> dict[str, Any]:
    """Other servers' packs holding any of the keys, as their makers signed them, and this
    server's word for since when it has had each: the packs that answer the most keys."""
    rows = await db.execute(
        select(Claim.pack, func.count())
        .select_from(Claim, ClaimPack)
        .where(Claim.key.in_(keys), *_passable(me.id, asker, days))
        .group_by(Claim.pack)
        .order_by(func.count().desc(), Claim.pack)
        .limit(MOST_PASSED)
    )
    hashes = [named for named, _ in rows]
    if not hashes:
        return {}
    packs = list(await db.scalars(select(ClaimPack).where(ClaimPack.hash.in_(hashes))))
    vouch = json.dumps(
        {
            "from": me.id,
            "made": utcnow().isoformat(),
            "held": {one.hash: one.received_at.isoformat() for one in packs},
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return {
        "passed": [
            {"pack": one.body, "signature": one.signature, "key": one.public_key} for one in packs
        ],
        "vouch": vouch,
        "vouch_signature": signing.b64(me.private.sign(VOUCHES + vouch.encode())),
    }


async def pack(
    db: AsyncSession,
    me: OurKey,
    keys: list[str],
    asker: Peer | None = None,
    days: int = 0,
) -> dict[str, Any]:
    """A pack of this server's claims for the keys: the text, and its signature. With
    `days`, also other servers' packs for the keys it has no claim of its own for."""
    keys = keys[:PAGE]
    own = await _own(db, keys)
    body = json.dumps(
        {"from": me.id, "made": utcnow().isoformat(), "claims": own},
        sort_keys=True,
        separators=(",", ":"),
    )
    await totals.add(db, totals.GIVEN, len(own))  # (for the server's achievements)
    out: dict[str, Any] = {
        "pack": body,
        "signature": signing.b64(me.private.sign(SIGNS + body.encode())),
    }
    answered = {claim["key"] for claim in own}
    rest = [key for key in keys if key not in answered and claims.KEY.match(key)]
    if asker is not None and days > 0 and rest:
        out |= await _passed(db, me, asker, rest, days)
    return out


# --- reading what another server says: strictly ---------------------------------------------

_Short = Annotated[str, StringConstraints(max_length=80)]
_Title = Annotated[str, StringConstraints(max_length=500)]
_Mbid = Annotated[str, StringConstraints(pattern=r"^[0-9a-f-]{36}$")]
_When = Annotated[str, StringConstraints(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Country(_Strict):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None


class _Member(_Strict):
    mbid: _Mbid
    name: Annotated[str, StringConstraints(max_length=200)]
    instruments: list[_Short] = Field(max_length=20)
    begin: _When | None
    end: _When | None
    current: bool
    founder: bool


class _Members(_Strict):
    group: bool
    members: list[_Member] = Field(max_length=40)


class _Release(_Strict):
    title: _Title
    artist: _Title
    type: Annotated[str, StringConstraints(max_length=40)] | None
    first_released: _When | None
    label: Annotated[str, StringConstraints(max_length=255)] | None
    genres: list[_Short] = Field(max_length=claims.MOST_GENRES)
    tracks: list[tuple[int, int, _Title]] = Field(max_length=claims.MOST_TRACKS)


class _By(_Strict):
    mbid: _Mbid
    name: Annotated[str, StringConstraints(max_length=200)]
    count: int = Field(ge=1)


class _Cover(_Strict):
    cover: bool | None
    work: _Mbid | None
    title: _Title | None
    artist: _Mbid | None
    name: Annotated[str, StringConstraints(max_length=200)] | None
    by: list[_By] = Field(max_length=claims.MOST_BY)


class _Missing(_Strict):
    missing: bool


class _ClaimIn(_Strict):
    key: Annotated[str, StringConstraints(pattern=claims.KEY.pattern)]
    value: dict[str, Any]
    asked: Annotated[str, StringConstraints(max_length=300)]
    fetched: str
    raw: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None


class _PackIn(_Strict):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=True)
    signer: Annotated[str, StringConstraints(max_length=32)] = Field(alias="from")
    made: str
    claims: list[_ClaimIn] = Field(max_length=PAGE)


class _VouchIn(_Strict):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=True)
    signer: Annotated[str, StringConstraints(max_length=32)] = Field(alias="from")
    made: str
    held: dict[Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")], str] = Field(
        max_length=MOST_PASSED
    )


class _SummaryIn(BaseModel):
    version: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    same: bool = False
    hashes: int = Field(default=0, ge=0, le=20)
    bits: str = ""


def clean(key: str, value: dict[str, Any]) -> dict[str, Any]:
    """A claim's value, checked: the fields its kind has and nothing else, within their
    sizes. Raises ValueError otherwise."""
    kind = key.split("/", 1)[0]
    try:
        if kind == COUNTRY:
            return _Country.model_validate(value).model_dump()
        if kind == MEMBERS:
            return _Members.model_validate(value).model_dump()
        if kind == COVER:
            out = _Cover.model_validate(value).model_dump()
            # The artist named is one of those the claim itself says recorded the song.
            if out["artist"] and claims.named(out, mbid=out["artist"]) is None:
                raise ValueError(f"{key}: names an artist it doesn't list")
            if bool(out["artist"]) != bool(out["name"]) or (out["artist"] and not out["cover"]):
                raise ValueError(f"{key}: an artist without a name, or without a cover")
            return out
        if value.get("missing") is True and len(value) == 1:
            return _Missing.model_validate(value).model_dump()
        out = _Release.model_validate_json(json.dumps(value)).model_dump()
        out["tracks"] = [list(track) for track in out["tracks"]]
        return out
    except ValidationError as exc:
        raise ValueError(f"{key}: {exc.error_count()} things wrong") from exc


CLOSE = 0.05  # how much of a text may differ and still be the same thing, tidied since
CLOSE_FROM = 8  # the length from which one letter may differ


def _folded(text: str) -> str:
    """A text's letters and digits: no case, accents, punctuation or spaces."""
    flat = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in flat if c.isalnum())


def _distance(a: str, b: str, most: int) -> int:
    """How many letters to add, drop, change or swap with the next to get from one to the
    other (anything over `most` is just "more")."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    before: list[int] = []
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            cost = min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, before[j - 2] + 1)
            new.append(cost)
        before, row = row, new
    return row[-1]


def close(said: object, found: object) -> bool:
    """Whether two texts are the same thing: the same once case, accents, punctuation and
    spaces are set aside (an apostrophe or an umlaut put right at the source since), or
    within a letter of it for a text of some length, a twentieth for a long one."""
    a, b = str(said or ""), str(found or "")
    if a == b:
        return True
    if not a or not b:
        return False
    x, y = _folded(a), _folded(b)
    if not x or not y:
        return False  # (all punctuation, and not the same: nothing to go by)
    if x == y:
        return True
    longer = max(len(x), len(y))
    most = max(1 if longer >= CLOSE_FROM else 0, int(longer * CLOSE))
    return most > 0 and _distance(x, y, most) <= most


def _same_date(said: object, found: object) -> bool:
    """The same date, or one saying more of it than the other (1997 and 1997-05-21)."""
    a, b = str(said or ""), str(found or "")
    return a == b or bool(a and b and (a.startswith(b) or b.startswith(a)))


SAME, NEAR, DIFFERENT = "same", "near", "different"


def compare(key: str, said: dict[str, Any], found: dict[str, Any]) -> str:
    """What a server said the source says, beside what the source says: SAME; NEAR, which
    is off by a spelling, an accent or how exact a date is (not right, so the source's own
    answer is used, but nothing a server is stopped for: sources are tidied all the time);
    or DIFFERENT."""
    if same(key, said, found, exact=True):
        return SAME
    return NEAR if same(key, said, found) else DIFFERENT


def same(key: str, said: dict[str, Any], found: dict[str, Any], *, exact: bool = False) -> bool:
    """Whether what a server said the source says is what the source says. `exact`: to the
    letter. Otherwise what a careful person would call the same: texts may differ as
    `close` allows, and a date may have become more exact. Either way genres are votes, and
    drift: most of those given must still be there."""

    def text(a: object, b: object) -> bool:
        return (a or None) == (b or None) if exact else close(a, b)

    kind = key.split("/", 1)[0]
    if kind == COUNTRY:
        return said.get("code") == found.get("code")
    if kind == MEMBERS:

        def who(value: dict[str, Any]) -> set[tuple[str, bool]]:
            return {
                (str(m.get("mbid")), bool(m.get("current"))) for m in value.get("members") or []
            }

        return bool(said.get("group")) == bool(found.get("group")) and who(said) == who(found)
    if kind == COVER:
        # The song, and that the artist named has recorded it as their own: which of those
        # who have is the original is the server's word (another source's), not checked.
        if said.get("cover") != found.get("cover") or said.get("work") != found.get("work"):
            return False
        return not said.get("artist") or claims.named(found, mbid=said["artist"]) is not None
    if said.get("missing") or found.get("missing"):
        return bool(said.get("missing")) == bool(found.get("missing"))
    for name in ("title", "artist", "label"):
        if not text(said.get(name), found.get(name)):
            return False
    if (said.get("type") or None) != (found.get("type") or None):
        return False
    if exact:
        if (said.get("first_released") or None) != (found.get("first_released") or None):
            return False
    elif not _same_date(said.get("first_released"), found.get("first_released")):
        return False
    theirs_, ours = said.get("tracks") or [], found.get("tracks") or []
    if len(theirs_) != len(ours):
        return False
    for a, b in zip(theirs_, ours, strict=True):
        if list(a[:2]) != list(b[:2]) or not text(a[2], b[2]):
            return False
    theirs = {_folded(str(g)) for g in said.get("genres") or []}
    return len(theirs & {_folded(str(g)) for g in found.get("genres") or []}) * 2 >= len(theirs)


# --- taking --------------------------------------------------------------------------------


async def state(db: AsyncSession, peer_id: int) -> PeerMetadata:
    row = await db.get(PeerMetadata, peer_id)
    if row is None:
        row = PeerMetadata(peer_id=peer_id, take=False, evidence=[])
        db.add(row)
        await db.flush()
    return row


async def purge(db: AsyncSession, peer_id: int) -> int:
    """Take out everything a paired server gave: its claims, what they were put in for, and
    what they suggested. (The packs with a claim that didn't match stay, as evidence.)
    Returns how many claims went."""
    gone = await db.execute(delete(Claim).where(Claim.peer_id == peer_id))
    for model in (ArtistArea, BandMembers, MetadataSuggestion):
        await db.execute(delete(model).where(model.peer_id == peer_id))
    await db.execute(
        delete(ClaimPack).where(ClaimPack.peer_id == peer_id, ClaimPack.flagged.is_(False))
    )
    return int(getattr(gone, "rowcount", 0) or 0)


async def set_take(db: AsyncSession, peer_id: int, on: bool) -> PeerMetadata:
    """Turn taking a paired server's metadata on (a fresh start, also after it was stopped)
    or off (what it gave is taken out)."""
    row = await state(db, peer_id)
    if on and (not row.take or row.stopped_at is not None):
        row.take, row.stopped_at, row.kept_at, row.problem = True, None, None, None
        row.checked = row.mismatches = 0
    elif not on:
        row.take = False
        row.taken = 0
        row.summary = row.summary_version = None
        await purge(db, peer_id)
    return row


# The library's recordings (the file's MusicBrainz ID first, then the library's) nothing says
# whose song they are: no claim, and no answer of Cover songs' that settles it.
_COVERS_WANTED = text(
    """
    SELECT DISTINCT coalesce(m.tags ->> 'musicbrainz_trackid', t.mbid) AS mbid
    FROM tracks t
    LEFT JOIN media_files m ON m.library_id = t.library_id AND m.rating_key = t.rating_key
    LEFT JOIN song_covers c ON c.artist_key = t.artist_key AND c.title_norm = t.title_norm
    WHERE t.library_id = :sid AND t.section_key = :section
      AND coalesce(m.tags ->> 'musicbrainz_trackid', t.mbid) IS NOT NULL
      AND (c.artist_key IS NULL OR c.status IN ('unknown', 'error')
           OR (c.status = 'cover' AND c.original_artist IS NULL))
      AND NOT EXISTS (
          SELECT 1 FROM claims k
          WHERE k.key = 'cover/' || coalesce(m.tags ->> 'musicbrainz_trackid', t.mbid))
    """
)


async def wanted(db: AsyncSession, source: str = FRIENDS) -> list[str]:
    """What this server would otherwise ask the source: the library's releases, artists'
    countries and bands' members it holds no answer for, for the fields answers from
    `source` (friends, or the open network) are used or offered for."""
    own = await own_library.find(db)
    if own is None:
        return []
    rules = await claims.rules(db)
    out: list[str] = []
    if rules.any(source, (*ALBUM_FIELDS, IDENTITY), "fill", "suggest", "replace"):
        has = select(Claim.id).where(Claim.key == func.concat(f"{RELEASE}/", Album.mbid))
        out += [
            f"{RELEASE}/{mbid}"
            for mbid in await db.scalars(
                select(Album.mbid)
                .where(
                    Album.library_id == own.id,
                    Album.section_key == own_library.SECTION,
                    Album.mbid.is_not(None),
                    ~has.exists(),
                )
                .group_by(Album.mbid)
            )
        ]
    mine = (
        Artist.library_id == own.id,
        Artist.section_key == own_library.SECTION,
        Artist.mbid.is_not(None),
    )
    if rules.of(source, "countries") != NEVER:
        has = select(Claim.id).where(Claim.key == func.concat(f"{COUNTRY}/", Artist.mbid))
        known = select(ArtistArea.key).where(ArtistArea.key == func.concat("mbid:", Artist.mbid))
        out += [
            f"{COUNTRY}/{mbid}"
            for mbid in await db.scalars(
                select(Artist.mbid)
                .where(*mine, ~has.exists(), ~known.exists())
                .group_by(Artist.mbid)
            )
        ]
    if rules.of(source, "band_members") != NEVER:
        has = select(Claim.id).where(Claim.key == func.concat(f"{MEMBERS}/", Artist.mbid))
        known = select(BandMembers.mbid).where(BandMembers.mbid == Artist.mbid)
        out += [
            f"{MEMBERS}/{mbid}"
            for mbid in await db.scalars(
                select(Artist.mbid)
                .where(*mine, ~has.exists(), ~known.exists())
                .group_by(Artist.mbid)
            )
        ]
    if rules.of(source, ORIGINAL_ARTISTS) != NEVER:
        out += [
            f"{COVER}/{mbid}"
            for mbid in await db.scalars(
                _COVERS_WANTED, {"sid": own.id, "section": own_library.SECTION}
            )
        ]
    return [key for key in out if claims.KEY.match(key)]


async def _ask(
    http: httpx.AsyncClient, me: OurKey, peer: Peer, path: str, *, query: str = "",
    body: bytes = b"",
) -> Any:  # fmt: skip
    """A signed request's JSON answer (a POST when there's a body), or PairingError. A
    server that said it was busy isn't asked until its time is up: nobody is waiting for
    this."""
    if pairing.waiting(peer):
        raise pairing.busy(peer)
    method = "POST" if body else "GET"
    headers = signing.sign(
        me.private, me.id, method=method, path=path, query=query, body=body, to=peer.key_id
    )
    if body:
        headers["content-type"] = "application/json"
    began = time.monotonic()
    try:
        got = await http.request(
            method,
            f"{peer.address}{path}{'?' + query if query else ''}",
            headers=headers,
            content=body or None,
            timeout=pairing.TIMEOUT * 3,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise PairingError(f"{peer.name} couldn't be reached.") from exc
    pairing.timed(peer, (time.monotonic() - began) * 1000, len(got.content))
    if pairing.told_to_wait(peer, got):
        raise pairing.busy(peer)
    if got.status_code != 200:
        raise PairingError(f"{peer.name} answered {got.status_code}.")
    peer.last_reached_at = utcnow()
    try:
        return got.json()
    except ValueError as exc:
        raise PairingError(f"{peer.name} gave an answer that can't be read.") from exc


def _read_pack(peer: Peer, answer: Any, asked: set[str]) -> tuple[str, str, list[_ClaimIn]]:
    """A pack as a paired server gave it: its text, its signature and its claims, once the
    signature is the server's own and everything in it is what was asked for and reads as it
    should. Raises PairingError otherwise."""
    unreadable = PairingError(f"{peer.name} gave metadata that can't be read.")
    if not isinstance(answer, dict):
        raise unreadable
    body, signature = answer.get("pack"), answer.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > 8_000_000:
        raise unreadable
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(peer.public_key))
        public.verify(signing.unb64(signature), SIGNS + body.encode())
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} gave metadata it hadn't signed.") from exc
    try:
        read = _PackIn.model_validate_json(body)
    except ValidationError as exc:
        raise unreadable from exc
    if read.signer != peer.key_id:
        raise unreadable
    for claim in read.claims:
        if claim.key not in asked or claim.asked != claims.asked(claim.key):
            raise unreadable
    return body, signature, read.claims


@dataclass(frozen=True)
class _Passed:
    """A pack a paired server passed on: checked as its maker's, with the claims wanted."""

    hash: str
    body: str
    signature: str
    public_key: str
    maker: str
    since: dt.datetime
    claims: list[_ClaimIn]


def _read_passed(
    peer: Peer, answer: Any, asked: set[str], me: str, days: int, now: dt.datetime
) -> list[_Passed]:
    """The packs a paired server passed on, each once it's certain that: the server signed
    for having had it, for at least `days` days; its maker signed it, with the key its id
    is made from; and it reads as a pack should. Of its claims, those asked for. Raises
    PairingError otherwise: a server that passes on something unreadable gave nothing."""
    unreadable = PairingError(f"{peer.name} passed on metadata that can't be read.")
    passed = answer.get("passed") if isinstance(answer, dict) else None
    if passed is None:
        return []
    vouch, vouched = answer.get("vouch"), answer.get("vouch_signature")
    if not isinstance(passed, list) or len(passed) > MOST_PASSED:
        raise unreadable
    if not isinstance(vouch, str) or not isinstance(vouched, str) or len(vouch) > 100_000:
        raise unreadable
    try:
        Ed25519PublicKey.from_public_bytes(signing.unb64(peer.public_key)).verify(
            signing.unb64(vouched), VOUCHES + vouch.encode()
        )
        held = _VouchIn.model_validate_json(vouch)
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} passed on metadata it hadn't signed for.") from exc
    if held.signer != peer.key_id:
        raise unreadable
    out: list[_Passed] = []
    for one in passed:
        if not isinstance(one, dict):
            raise unreadable
        body, signature, public = one.get("pack"), one.get("signature"), one.get("key")
        if not (isinstance(body, str) and isinstance(signature, str) and isinstance(public, str)):
            raise unreadable
        if len(body) > 8_000_000 or len(public) > 64:
            raise unreadable
        named = hashlib.sha256(body.encode()).hexdigest()
        try:
            key = signing.unb64(public)
            Ed25519PublicKey.from_public_bytes(key).verify(
                signing.unb64(signature), SIGNS + body.encode()
            )
            read = _PackIn.model_validate_json(body)
            since = dt.datetime.fromisoformat(held.held[named])
            made = dt.datetime.fromisoformat(read.made)
        except (InvalidSignature, ValueError, KeyError, binascii.Error) as exc:
            raise unreadable from exc
        if read.signer != signing.key_id(key) or since.tzinfo is None or made.tzinfo is None:
            raise unreadable
        # It can't have had the pack before it was made, nor for less time than was asked.
        if since < made - dt.timedelta(minutes=5) or since > now - dt.timedelta(days=days):
            raise unreadable
        if read.signer in (me, peer.key_id):
            continue  # our own come back, or its own: asked of it directly
        wanted_here = [
            claim
            for claim in read.claims
            if claim.key in asked and claim.asked == claims.asked(claim.key)
        ]
        if wanted_here:
            out.append(_Passed(named, body, signature, public, read.signer, since, wanted_here))
    return out


async def _summary(
    db: AsyncSession,
    http: httpx.AsyncClient,
    me: OurKey,
    peer: Peer,
    row: PeerMetadata,
    days: int = 0,
) -> None:
    """The paired server's summary, fetched again when it has changed."""
    query = f"known={row.summary_version}" if row.summary_version and row.summary else ""
    if days > 0:
        query = f"{query}&held={days}" if query else f"held={days}"
    try:
        got = _SummaryIn.model_validate(
            await _ask(http, me, peer, "/federation/claims/summary", query=query)
        )
        if got.same and row.summary:
            return
        bits = base64.b64decode(got.bits, validate=True)
    except (ValidationError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} gave a summary that can't be read.") from exc
    if not bits or len(bits) > MOST_SUMMARY:
        raise PairingError(f"{peer.name} gave a summary that can't be read.")
    row.summary, row.summary_hashes, row.summary_version = bits, got.hashes, got.version


async def _keep(
    db: AsyncSession,
    peer: Peer,
    named: str,
    body: str,
    signature: str,
    public_key: str,
    given: list[_ClaimIn],
    now: dt.datetime,
    rng: random.Random,
    one_in: int,
    *,
    maker: str | None = None,
    since: dt.datetime | None = None,
) -> int:
    """Keep a pack's claims as the paired server's (with who made the pack, when it wasn't
    that server). How many. Raises PairingError when one can't be read."""
    unreadable = PairingError(f"{peer.name} gave metadata that can't be read.")
    rows = []
    for claim in given:
        try:
            value = clean(claim.key, claim.value)
            fetched = dt.datetime.fromisoformat(claim.fetched)
        except ValueError as exc:
            raise unreadable from exc
        if fetched.tzinfo is None or fetched > now + dt.timedelta(minutes=5):
            raise unreadable
        rows.append((claim, value, fetched))
    if not rows:
        return 0
    await db.execute(
        insert(ClaimPack)
        .values(
            hash=named, peer_id=peer.id, peer_name=peer.name, key_id=maker or peer.key_id,
            public_key=public_key, signature=signature, body=body, claims=len(rows),
        )
        .on_conflict_do_nothing()
    )  # fmt: skip
    stmt = insert(Claim).values(
        [
            {
                "key": claim.key, "value": value, "source": claims.SOURCE,
                "asked": claim.asked, "fetched_at": fetched, "raw_hash": claim.raw,
                "peer_id": peer.id, "pack": named, "maker": maker, "held_since": since,
                "spot": "due" if rng.randrange(one_in) == 0 else None,
            }
            for claim, value, fetched in rows
        ]
    )  # fmt: skip
    kept = ("value", "asked", "fetched_at", "raw_hash", "pack", "maker", "held_since", "spot")
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["key", "peer_id"],
            index_where=Claim.peer_id.is_not(None),
            set_={name: stmt.excluded[name] for name in kept},
        )
    )
    return len(rows)


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    me: OurKey,
    peer: Peer,
    *,
    rng: random.Random | None = None,
    one_in: int = ONE_IN,
) -> int:
    """Ask a paired server for what this server would otherwise ask the source. Returns how
    many claims came. A problem is kept on the pairing's state, and nothing is taken."""
    rng = rng or random.Random()  # noqa: S311 (which claims to check, not a secret)
    row = await state(db, peer.id)
    if not row.take or row.stopped_at is not None:
        return 0
    peer_id, name = peer.id, peer.name
    taken = 0
    days = await passed_days(db)
    try:
        await _summary(db, http, me, peer, row, days)
        assert row.summary is not None
        keys = [k for k in await wanted(db) if may_hold(row.summary, row.summary_hashes, k)]
        for start in range(0, len(keys), PAGE):
            batch = keys[start : start + PAGE]
            asking: dict[str, Any] = {"keys": batch}
            if days > 0:
                asking["held"] = days
            answer = await _ask(
                http, me, peer, "/federation/claims", body=json.dumps(asking).encode()
            )
            body, signature, given = _read_pack(peer, answer, set(batch))
            now = utcnow()
            passed = _read_passed(peer, answer, set(batch), me.id, days, now) if days else []
            named = hashlib.sha256(body.encode()).hexdigest()
            came = await _keep(
                db, peer, named, body, signature, peer.public_key, given, now, rng, one_in
            )
            got = {claim.key for claim in given}
            for one in passed:
                # Its own answer to a key comes first; then the first pack that has it.
                fresh = [claim for claim in one.claims if claim.key not in got]
                got |= {claim.key for claim in fresh}
                came += await _keep(
                    db, peer, one.hash, one.body, one.signature, one.public_key, fresh, now,
                    rng, one_in, maker=one.maker, since=one.since,
                )  # fmt: skip
            taken += came
            await db.commit()
        row = await state(db, peer_id)
        if taken:
            # A server's first claims: one of them is checked, however few there are.
            checked = await db.scalar(
                select(func.count())
                .select_from(Claim)
                .where(Claim.peer_id == peer_id, Claim.spot.is_not(None))
            )
            if not checked:
                await _more(db, peer_id, 1)
            row.taken += taken
            row.taken_at = utcnow()
        row.problem = None
    except PairingError as exc:
        await db.rollback()
        row = await state(db, peer_id)
        row.problem = str(exc)
        log.info("Metadata from %s: %s", name, exc)
    await db.commit()
    return taken


# --- spot checks ---------------------------------------------------------------------------


async def _more(db: AsyncSession, peer_id: int, count: int, maker: str | None = None) -> None:
    """Pick more of a server's claims to check: with `maker`, first those it passed on from
    that server."""
    picked = (
        select(Claim.id)
        .where(Claim.peer_id == peer_id, Claim.spot.is_(None))
        .order_by((func.coalesce(Claim.maker, "") != (maker or "")), func.random())
        .limit(count)
    )
    await db.execute(
        update(Claim)
        .where(Claim.id.in_(picked))
        .values(spot="due")
        .execution_options(synchronize_session=None)
    )


async def stop(db: AsyncSession, row: PeerMetadata) -> None:
    """Too many of a server's claims didn't match the source: nothing more is taken from
    it. What it gave stays as it is (the claims that didn't match aside: for those the
    source's answer is this server's own now), for an admin to look at and keep or remove."""
    row.stopped_at = utcnow()
    row.kept_at = None
    row.problem = (
        f"{row.mismatches} of the {row.checked} answers checked weren't what MusicBrainz says. "
        "Nothing more is taken from this server."
    )
    row.summary = row.summary_version = None


async def _mismatch(
    db: AsyncSession, row: PeerMetadata, claim: Claim, found: dict[str, Any], raw: str | None
) -> None:
    now = utcnow()
    row.mismatches += 1
    row.evidence = [
        {"key": claim.key, "said": claim.value, "found": found, "pack": claim.pack,
         "maker": claim.maker, "at": now.isoformat()},
        *row.evidence,
    ][:MOST_EVIDENCE]  # fmt: skip
    claim.spot, claim.spot_at, claim.found = "mismatch", now, found
    if claim.pack:
        await db.execute(update(ClaimPack).where(ClaimPack.hash == claim.pack).values(flagged=True))
    # What the source says is this server's own answer now, and its own always wins.
    await own_answer(db, claim.key, found, raw, now)
    await _drop_members(db, claim.key)
    if row.stopped_at is None:
        await _more(db, row.peer_id, MORE, claim.maker)


async def _drop_members(db: AsyncSession, key: str) -> None:
    """A band's members as other servers gave them, when they weren't right: they're looked
    up here, with their biographies, when the band is shown."""
    kind, mbid = key.split("/", 1)
    if kind == MEMBERS:
        await db.execute(
            delete(BandMembers).where(BandMembers.mbid == mbid, BandMembers.peer_id.is_not(None))
        )


async def own_answer(
    db: AsyncSession, key: str, found: dict[str, Any], raw: str | None, now: dt.datetime
) -> None:
    """What the source said when asked to check another server's answer is this server's
    own answer from then on (a band's members aside: those are looked up when shown)."""
    kind, mbid = key.split("/", 1)
    if kind in (RELEASE, COVER):
        await claims.keep(db, key, found, raw, now)
    elif kind == COUNTRY:
        stmt = insert(ArtistArea).values(
            key=f"mbid:{mbid}", country_code=found.get("code"), checked_at=now, peer_id=None
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["key"],
                set_={
                    "country_code": stmt.excluded.country_code,
                    "checked_at": stmt.excluded.checked_at,
                    "peer_id": None,
                },
            )
        )


async def check(
    db: AsyncSession, http: httpx.AsyncClient, limit: int = CHECKS
) -> tuple[int, list[int]]:
    """Ask the source about the claims picked for it. Returns how many were checked, and the
    paired servers that were stopped. Stops early when MusicBrainz is busy (tried next run)."""
    peers = await claims.trusted(db)
    if not peers:
        return 0, []
    done = 0
    stopped: list[int] = []
    due = list(
        await db.scalars(
            select(Claim.id)
            .where(Claim.spot == "due", Claim.peer_id.in_(peers))
            .order_by(Claim.id)
            .limit(limit)
        )
    )
    for claim_id in due:
        claim = await db.get(Claim, claim_id)
        if claim is None or claim.peer_id is None or claim.peer_id in stopped:
            continue
        if done:
            await asyncio.sleep(PAUSE)
        try:
            found, raw = await claims.fetch(http, claim.key)
        except musicbrainz.MusicBrainzError as exc:
            log.info("Checking paired servers' metadata paused: %s", exc)
            break
        row = await state(db, claim.peer_id)
        row.checked += 1
        done += 1
        how = compare(claim.key, claim.value, found)
        if how == SAME:
            claim.spot, claim.spot_at = "ok", utcnow()
        elif how == NEAR:
            # Off by a spelling or an accent: the source's answer is used, nothing more.
            claim.spot, claim.spot_at, claim.found = "near", utcnow(), found
            await own_answer(db, claim.key, found, raw, utcnow())
            await _drop_members(db, claim.key)
        else:
            await _mismatch(db, row, claim, found, raw)
            if (
                row.stopped_at is None
                and row.mismatches >= STOP_AT
                and row.mismatches > row.checked * STOP_SHARE
            ):
                await stop(db, row)
                stopped.append(row.peer_id)
                log.warning("Metadata from paired server %d stopped: %s", row.peer_id, row.problem)
        await db.commit()
    return done, stopped


# --- an admin's look at what a server gave ---------------------------------------------------


async def keep(db: AsyncSession, peer_id: int) -> PeerMetadata:
    """An admin has looked at what a stopped server gave, and it stays."""
    row = await state(db, peer_id)
    if row.stopped_at is not None:
        row.kept_at = utcnow()
    return row


async def check_all(db: AsyncSession, peer_id: int) -> int:
    """Pick every claim of a server's that hasn't been checked, to be asked of the source:
    so nobody has to go through them by eye. Returns how many."""
    picked = await db.execute(
        update(Claim)
        .where(Claim.peer_id == peer_id, Claim.spot.is_(None))
        .values(spot="due")
        .execution_options(synchronize_session=None)
    )
    return int(getattr(picked, "rowcount", 0) or 0)


async def counts(db: AsyncSession, peer_id: int) -> dict[str, dict[str, int]]:
    """A server's claims by kind (release, country, members, cover), and how each has checked out:
    ok, near (off by a spelling or an accent), mismatch, due (waiting to be checked) or
    unchecked."""
    out = {
        kind: {"ok": 0, "near": 0, "mismatch": 0, "due": 0, "unchecked": 0} for kind in claims.KINDS
    }
    kind_of = func.split_part(Claim.key, literal_column("'/'"), literal_column("1"))
    rows = await db.execute(
        select(kind_of, Claim.spot, func.count())
        .where(Claim.peer_id == peer_id)
        .group_by(kind_of, Claim.spot)
    )
    for kind, spot, count in rows:
        if kind in out:
            out[kind][spot or "unchecked"] = count
    return out


async def mismatches(
    db: AsyncSession, peer_id: int, offset: int = 0, limit: int = 50
) -> tuple[int, list[dict[str, Any]]]:
    """The claims of a server's that weren't what the source says, the latest first: what
    each is about (the album or artist in the library, where there is one), what the server
    said and what the source said."""
    which = (Claim.peer_id == peer_id, Claim.spot == "mismatch")
    total = await db.scalar(select(func.count()).select_from(Claim).where(*which)) or 0
    rows = list(
        await db.scalars(
            select(Claim)
            .where(*which)
            .order_by(Claim.spot_at.desc(), Claim.id)
            .offset(offset)
            .limit(limit)
        )
    )
    releases = [c.key.split("/", 1)[1] for c in rows if c.key.startswith(f"{RELEASE}/")]
    artists = [c.key.split("/", 1)[1] for c in rows if not c.key.startswith(f"{RELEASE}/")]
    names: dict[str, tuple[str | None, str | None]] = {}
    if covers := [c.key.split("/", 1)[1] for c in rows if c.key.startswith(f"{COVER}/")]:
        for mbid, title in await db.execute(
            select(Track.mbid, Track.title).where(Track.mbid.in_(covers))
        ):
            names.setdefault(str(mbid), (title, None))
    if releases:
        for mbid, title, artist in await db.execute(
            select(Album.mbid, Album.title, Artist.title)
            .outerjoin(
                Artist,
                (Artist.library_id == Album.library_id)
                & (Artist.rating_key == Album.artist_rating_key),
            )
            .where(Album.mbid.in_(releases))
        ):
            names.setdefault(str(mbid), (title, artist))
    if artists:
        for mbid, title in await db.execute(
            select(Artist.mbid, Artist.title).where(Artist.mbid.in_(artists))
        ):
            names.setdefault(str(mbid), (title, None))
    items = []
    for claim in rows:
        kind, mbid = claim.key.split("/", 1)
        about, by = names.get(mbid, (None, None))
        items.append(
            {
                "key": claim.key,
                "kind": kind,
                "title": about,
                "artist": by if kind == RELEASE else None,
                "said": claim.value,
                "found": claim.found or {},
                "pack": claim.pack,
                "at": claim.spot_at,
            }
        )
    return total, items
