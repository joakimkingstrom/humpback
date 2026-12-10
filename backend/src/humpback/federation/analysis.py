"""The sound analysis of a shared library's tracks, passed between paired servers.

Sharing a library (humpback.federation.serving, .shared) brings its catalogue. This brings
what humpback-sonic worked out about each of its tracks, so the friend's music is in what's
built on sound here: radios, the bridge between two tracks, "sounds like", the dials, and
the loudness that tracks are levelled by.

- **What's passed**: for each analysed track its audio id, its measurements and likeliest
  styles, and the two sets of numbers tracks are compared by (KINDS). Not the larger set the
  classifiers read, and not the numbers for every ten seconds.
- **Only between servers that analysed with the same version**: numbers from different
  versions of the analysis aren't comparable, so they aren't taken. A server with no
  analysis of its own takes the first paired server's, and others' that match it.
- **Asked for a little at a time** (`fetch`): first which tracks are analysed (their audio
  ids, thousands to a request), then the numbers for those not here yet. What's here stays.
- **Kept as our own is**: a row per track in `track_analyses`, and the numbers in a file a
  pairing (humpback.sonic_file.peer_file), which the hourly look copies in with ours. The
  tracks' places on the dials are worked out here, by this server's dials.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import math
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library, sonic_file
from humpback.db.models import (
    Peer,
    PeerLibrary,
    PlexServer,
    SharedItem,
    SonicImport,
    Track,
    TrackAnalysis,
)
from humpback.db.models.base import utcnow
from humpback.federation import shared
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

KINDS = ("effnet_track", "clap")
LISTED = 5000  # tracks to a request, when only their audio ids are asked for
PAGE = 200  # ...and with their numbers
_AUDIO = r"^[A-Za-z0-9:_.+-]{1,200}$"
MOST_DIMS = 4096


# --- the giving side ------------------------------------------------------------------------


async def version(db: AsyncSession, own: PlexServer) -> int:
    """Which version of the analysis this server's tracks were analysed by (0: none are)."""
    found = await db.get(SonicImport, own.id)
    return found.analysis_version if found and found.matched else 0


def _ours(own: PlexServer) -> Any:
    """The music folder's analysed tracks."""
    return (
        select(Track.rating_key, TrackAnalysis)
        .join(
            TrackAnalysis,
            (TrackAnalysis.server_id == Track.server_id)
            & (TrackAnalysis.rating_key == Track.rating_key),
        )
        .where(Track.server_id == own.id, Track.section_key == own_library.SECTION)
        .order_by(Track.rating_key)
    )


async def listed(db: AsyncSession, own: PlexServer, after: int) -> list[list[Any]]:
    """Which tracks are analysed: [key, audio id] for those with keys above `after`."""
    rows = await db.execute(_ours(own).where(Track.rating_key > after).limit(LISTED))
    return [[key, analysis.audio_id] for key, analysis in rows]


async def full(
    db: AsyncSession, data_dir: Path, own: PlexServer, keys: list[int]
) -> list[dict[str, Any]]:
    """These tracks' analysis: measurements, styles, and the numbers they're compared by."""
    rows = (await db.execute(_ours(own).where(Track.rating_key.in_(keys[:PAGE])))).all()
    audio_ids = [analysis.audio_id for _, analysis in rows]
    numbers = {
        kind: await asyncio.to_thread(sonic_file.raw, data_dir, kind, audio_ids) for kind in KINDS
    }
    return [
        {
            "key": key,
            "audio_id": analysis.audio_id,
            "measures": analysis.measures,
            "styles": analysis.styles,
            "numbers": {
                kind: base64.b64encode(numbers[kind][analysis.audio_id]).decode()
                for kind in KINDS
                if analysis.audio_id in numbers[kind]
            },
        }
        for key, analysis in rows
    ]


# --- the receiving side (what the other server says is taken strictly) ----------------------


class _Listed(BaseModel):
    version: int = Field(ge=0, le=1_000_000)
    items: list[tuple[int, str]] = Field(max_length=LISTED)


class _Analysed(BaseModel):
    key: int
    audio_id: str = Field(pattern=_AUDIO)
    measures: dict[str, float | str] = Field(default_factory=dict, max_length=200)
    styles: list[tuple[str, float]] = Field(default_factory=list, max_length=20)
    numbers: dict[str, str] = Field(default_factory=dict, max_length=len(KINDS))


def _measures(given: dict[str, float | str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in given.items():
        if len(name) > 64:
            continue
        if isinstance(value, str):
            out[name] = value[:200]
        elif math.isfinite(value):
            out[name] = round(value, 4)
    return out


def _numbers(given: dict[str, str]) -> list[tuple[str, bytes]]:
    """A track's numbers by kind, as 16-bit floats: those that are what they should be."""
    out = []
    for kind in KINDS:
        try:
            data = base64.b64decode(given.get(kind, ""), validate=True)
        except binascii.Error, ValueError:
            continue
        if not data or len(data) % 2 or len(data) // 2 > MOST_DIMS:
            continue
        if not bool(np.isfinite(np.frombuffer(data, dtype="<f2")).all()):
            continue
        out.append((kind, data))
    return out


async def our_version(db: AsyncSession, data_dir: Path, own: PlexServer, peer_id: int) -> int:
    """The version of the analysis a paired server's numbers have to be of: our own tracks',
    else what another pairing already gave (0: any will do)."""
    found = await db.get(SonicImport, own.id)
    if found and found.matched and found.analysis_version:
        return found.analysis_version
    for file in sonic_file.peer_files(data_dir):
        if file != sonic_file.peer_file(data_dir, peer_id):
            other = await asyncio.to_thread(sonic_file.peer_version, file)
            if other:
                return other
    return 0


async def _drop(db: AsyncSession, own: PlexServer, keys: list[int]) -> None:
    for start in range(0, len(keys), 5000):
        await db.execute(
            delete(TrackAnalysis).where(
                TrackAnalysis.server_id == own.id,
                TrackAnalysis.rating_key.in_(keys[start : start + 5000]),
            )
        )


async def fetch(
    db: AsyncSession,
    http: httpx.AsyncClient,
    me: OurKey,
    peer: Peer,
    own: PlexServer,
    person: str,
    data_dir: Path,
) -> int:
    """Bring a paired server's analysis of the tracks it shares up to date here (on
    `person`'s behalf: one of ours it's shared with). Commits as it goes, so what's been
    fetched stays if it's cut short (PairingError). Returns how many of its tracks are
    analysed here."""
    sid, pid, name = own.id, peer.id, peer.name
    file = sonic_file.peer_file(data_dir, pid)
    # The tracks this pairing shares that are played from there: their key there, ours here.
    ours = dict(
        (
            await db.execute(
                select(SharedItem.remote_key, SharedItem.rating_key)
                .join(
                    Track,
                    (Track.server_id == SharedItem.server_id)
                    & (Track.rating_key == SharedItem.rating_key),
                )
                .where(
                    SharedItem.server_id == sid,
                    SharedItem.peer_id == pid,
                    SharedItem.kind == "track",
                    Track.section_key == shared.SECTION,
                )
            )
        ).all()
    )
    library = await db.get(PeerLibrary, pid)

    async def note(analysed: int, said: str | None) -> None:
        if library is not None:
            library.analysed, library.analysis_note = analysed, said
        await db.commit()

    theirs = 0
    there: dict[int, str] = {}  # their key: its audio id
    after = 0
    while True:
        try:
            got = _Listed.model_validate(
                await shared._get(http, me, peer, "/federation/analysis", f"after={after}", person)
            )
        except ValidationError as exc:
            raise PairingError(f"{name} gave an analysis that can't be read.") from exc
        theirs = got.version
        if not got.items:
            break
        if min(key for key, _ in got.items) <= after:
            raise PairingError(f"{name} gave an analysis that can't be read.")
        there.update(got.items)
        after = max(key for key, _ in got.items)
    wanted = {ours[key]: audio for key, audio in there.items() if key in ours}
    mine = await our_version(db, data_dir, own, pid)
    if not wanted or (mine and theirs != mine):
        # Nothing of theirs is analysed, or not by the version ours is: none is kept.
        await _drop(db, own, list(ours.values()))
        await asyncio.to_thread(sonic_file.peer_keep, file, set())
        said = None
        if wanted:
            said = (
                f"{name} analysed its music with another version of the analyser than this "
                "server's, so its tracks aren't in what goes by sound here."
            )
        await note(0, said)
        return 0

    have = dict(
        (
            await db.execute(
                select(TrackAnalysis.rating_key, TrackAnalysis.audio_id).where(
                    TrackAnalysis.server_id == sid
                )
            )
        ).all()
    )
    kept = await asyncio.to_thread(sonic_file.peer_has, file)
    if await asyncio.to_thread(sonic_file.peer_version, file) not in (None, theirs):
        kept = {}  # (made by another version: all of it is fetched again)
    # (A track counts as here by the first kind, the one "sounds alike" goes by: one the
    # other server has no second kind for isn't asked for again every hour.)
    complete = kept.get(KINDS[0], set())
    back = {key: remote for remote, key in ours.items()}
    todo = sorted(
        back[key]
        for key, audio in wanted.items()
        if have.get(key) != audio or audio not in complete
    )
    for start in range(0, len(todo), PAGE):
        keys = ",".join(str(key) for key in todo[start : start + PAGE])
        said = await shared._get(http, me, peer, "/federation/analysis", f"keys={keys}", person)
        try:
            items = [_Analysed.model_validate(item) for item in said["items"]]
        except (ValidationError, KeyError, TypeError) as exc:
            raise PairingError(f"{name} gave an analysis that can't be read.") from exc
        rows = []
        numbers: list[tuple[str, str, bytes]] = []
        for item in items:
            # (Only what was listed, for the track it was listed for.)
            if there.get(item.key) != item.audio_id or item.key not in ours:
                continue
            rows.append(
                {
                    "server_id": sid,
                    "rating_key": ours[item.key],
                    "audio_id": item.audio_id,
                    "measures": _measures(item.measures),
                    "styles": [[style[:200], round(score, 4)] for style, score in item.styles][
                        : sonic_file.STYLES_KEPT
                    ],
                }
            )
            numbers.extend((item.audio_id, kind, data) for kind, data in _numbers(item.numbers))
        if numbers:
            await asyncio.to_thread(sonic_file.peer_write, file, theirs, numbers)
        if rows:
            statement = insert(TrackAnalysis).values(rows)
            await db.execute(
                statement.on_conflict_do_update(
                    index_elements=[TrackAnalysis.server_id, TrackAnalysis.rating_key],
                    set_={
                        column: statement.excluded[column]
                        for column in ("audio_id", "measures", "styles")
                    },
                )
            )
        await db.commit()

    # What it no longer shares, or no longer has analysed.
    await _drop(db, own, [key for key in ours.values() if key not in wanted])
    await asyncio.to_thread(sonic_file.peer_keep, file, set(wanted.values()))
    # (The dials place a server's tracks from its row here, also one with no analyser.)
    await db.execute(
        insert(SonicImport).values(server_id=sid, imported_at=utcnow()).on_conflict_do_nothing()
    )
    analysed = (
        await db.scalar(
            select(func.count())
            .select_from(TrackAnalysis)
            .where(TrackAnalysis.server_id == sid, TrackAnalysis.rating_key.in_(list(wanted)))
        )
    ) or 0
    await note(analysed, None)
    log.info("%s's library: %s of its tracks' sound analysed here", name, analysed)
    return analysed


async def tidy(db: AsyncSession, data_dir: Path) -> None:
    """Remove the numbers of pairings that are no more, or that share nothing here now."""
    having = set(await db.scalars(select(PeerLibrary.peer_id)))
    for file in sonic_file.peer_files(data_dir):
        if not file.stem.isdigit() or int(file.stem) not in having:
            await asyncio.to_thread(file.unlink, missing_ok=True)
