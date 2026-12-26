"""The sound analysis, shared over the open network.

Analysing a library takes days. A server that has done it can give what it worked out to
servers that hold the same recordings, so they have "sounds like", radios, the dials and
levelling long before their own analyser gets there (or with no analyser at all).

- **What's given**: for a recording (its MusicBrainz ID) the measurements, the likeliest
  styles and the two sets of numbers tracks are compared by (humpback.federation.analysis.
  KINDS), each with the name of the model that made it. Only a server's own analysis of
  its own files: what it was given by others isn't passed on.
- **Models**: numbers of different models can't be compared. A server says which models it
  has in its record of itself (humpback.federation.census), the asker names the models it
  goes by, and only those numbers are sent. A server with no analysis of its own takes
  the models of the first server it's given by, and goes by them from then on.
- **Only for a slow analyser** (`worth_taking`): a server whose own analyser gets through
  the library quickly has no use for it, so it never asks (and isn't offered the choice):
  that's when even the quick level takes more than SLOW_SECONDS a track here, the tracks it
  does at once counted. With no analyser, the worker's own timing of this machine says what
  the analyser would take (humpback.cpu_probe). Giving doesn't depend on it.
  Paired servers give theirs whatever the speed (humpback.federation.friends_analysis).
- **Asking** (`take`, after a meeting, of a server with standing here): first which
  recordings of one bucket the server has analysed (a bucket is the first byte of the ID's
  SHA-256), then the analysis of those this server holds and hasn't analysed. What's asked
  for says which recordings the asker has; that's the price of not fetching everything.
- **Matched by the recording**, not the file: another master of the same recording is
  taken as that recording, if its length is within a few seconds.
- **Believed when**: a server that has analysed music of its own believes one giver with
  standing, since it will check (below). One that has analysed nothing can't check, so it
  holds what it's given (`network_analysis_offers`) until servers with standing on
  `standing.AGREE` unrelated networks gave numbers alike for the track (`agree`).
- **Until our own**: what's given stands in until this server's analyser has heard the
  track. Then the two are compared (`check`): given numbers that are no more like the
  track than any other track is are a mismatch against the server that gave them, counted
  like a wrong answer (humpback.federation.standing); ones that match count for it.
- **Kept as our own is**: a row a track in `track_analyses`, the numbers in
  DATA_DIR/sonic/network.db (copied out with ours by the hourly look), and who gave what
  in `network_analyses`.
"""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import json
import logging
import random
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import cpu_probe, own_library, sonic_file, sonic_settings, work_pool
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    Library,
    NetworkAnalysis,
    NetworkAnalysisOffer,
    OpenServer,
    Peer,
    PeerExchange,
    SonicImport,
    Track,
    TrackAnalysis,
)
from humpback.db.models.base import utcnow
from humpback.federation import analysis, friends, open_network, signing, standing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/analysis"
# Seconds a track (at the quick level, the tracks done at once counted) above which this
# server's own analyser is slow enough for other servers' analysis to be worth taking: about
# 17,000 tracks a day, near what a day's budget through a buoy brings.
SLOW_SECONDS = 5.0
KINDS = analysis.KINDS
SETTINGS_KEY = "open_analysis"
ADOPTED_KEY = "open_analysis.adopted"  # the version and models of what was first taken
LISTED = 5000  # recordings in a bucket's list, at most
PAGE = 100  # recordings' analysis in one answer
A_MEETING = 2  # answers with analysis asked for at one meeting
FOLLOWS = 1 + A_MEETING  # the list, and those
AGAIN_DAYS = 7  # before a bucket is asked of the same server again
CLOSE_S = 5.0  # how far a track's length may be from ours for it to be the same recording
LIST_AT_MOST = 600_000  # bytes read of a list
READ_AT_MOST = 2_000_000  # ...and of an answer with analysis
OTHERS = 50  # tracks of our own a given analysis is held up against
RIGHT = 0.1  # the share of them that may be more like the track for it to count as right
WRONG = 0.5  # ...and from where it's a mismatch
NETWORKS = standing.AGREE  # unrelated networks that must agree, with no analysis of our own
ALIKE = 0.9  # how alike (cosine) two servers' numbers for a track must be to agree
LEAST_OTHERS = 10  # with fewer tracks of our own to hold it against, nothing is said
_MBID = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"


class NotGiven(Exception):
    """This server doesn't give its analysis."""


def bucket(mbid: str) -> int:
    return hashlib.sha256(mbid.encode()).digest()[0]


# --- the switches ---------------------------------------------------------------------------


async def switches(db: AsyncSession) -> dict[str, bool]:
    """Whether this server gives its analysis to the open network's servers, and takes
    theirs: both, unless an admin said otherwise."""
    kept = await get_instance_value(db, SETTINGS_KEY)
    kept = kept if isinstance(kept, dict) else {}
    return {"give": kept.get("give") is not False, "take": kept.get("take") is not False}


async def worth_taking(db: AsyncSession) -> tuple[bool, float | None]:
    """Whether other servers' analysis is worth taking here, and the seconds a track this
    server's analyser needs at its quick level, the tracks it does at once counted (None:
    not known yet, and so not offered). Its own timing when there's an analyser; else the
    worker's timing of this machine."""
    found = await sonic_settings.found(db)
    if not found:
        probed = await cpu_probe.found(db)
        if probed is None:
            return False, None
        seconds = float(probed["seconds_a_track"])
        return seconds > SLOW_SECONDS, seconds
    bench = found.get("benchmark")
    if not isinstance(bench, dict):
        return False, None
    jobs = (await sonic_settings.chosen(db))["jobs"] or bench.get("jobs") or 1
    try:
        seconds = float(bench["seconds"]["quick"]) / max(1, int(jobs))
    except KeyError, TypeError, ValueError:
        return False, None
    return seconds > SLOW_SECONDS, seconds


async def set_switches(db: AsyncSession, give: bool | None, take: bool | None) -> dict[str, bool]:
    now = await switches(db)
    if give is not None:
        now["give"] = give
    if take is not None:
        now["take"] = take
    await put_instance_value(db, SETTINGS_KEY, now)
    return now


# --- what this server has ---------------------------------------------------------------------


async def ours(db: AsyncSession, data_dir: Path, own: Library) -> tuple[int, dict[str, str]]:
    """The version of the analysis this server goes by and the model of each kind: its own
    analyser's, else what it adopted with the first analysis it was given. (0, {}): none."""
    held = (await asyncio.to_thread(sonic_file.models, data_dir))["models"]
    models = {kind: str(held[kind]) for kind in KINDS if held.get(kind)}
    found = await db.get(SonicImport, own.id)
    if found is not None and found.matched and found.analysis_version:
        return found.analysis_version, models
    adopted = await get_instance_value(db, ADOPTED_KEY)
    if isinstance(adopted, dict) and isinstance(adopted.get("models"), dict):
        try:
            return int(adopted.get("version") or 0), {
                kind: str(adopted["models"][kind]) for kind in KINDS if kind in adopted["models"]
            }
        except TypeError, ValueError:
            pass
    return 0, {}


def _own_analysed(own: Library) -> Any:
    """Our own files' tracks that our own analyser has heard, with a recording ID."""
    given = select(NetworkAnalysis.item_key).where(NetworkAnalysis.library_id == own.id)
    return (
        select(Track.mbid, func.min(Track.item_key).label("key"))
        .join(
            TrackAnalysis,
            (TrackAnalysis.library_id == Track.library_id)
            & (TrackAnalysis.item_key == Track.item_key),
        )
        .where(
            Track.library_id == own.id,
            Track.section_key == own_library.SECTION,
            Track.mbid.is_not(None),
            Track.item_key.not_in(given),
        )
        .group_by(Track.mbid)
    )


async def on_offer(db: AsyncSession, data_dir: Path) -> dict[str, Any] | None:
    """What this server says it has, for its record of itself: the version, the models and
    how many recordings. None when it gives nothing (turned off, or nothing analysed)."""
    own = await own_library.find(db)
    if own is None or not (await switches(db))["give"]:
        return None
    found = await db.get(SonicImport, own.id)
    if found is None or not found.matched or not found.analysis_version:
        return None
    models = (await ours(db, data_dir, own))[1]
    count = await db.scalar(select(func.count()).select_from(_own_analysed(own).subquery())) or 0
    if not models or not count:
        return None
    return {"version": found.analysis_version, "models": models, "tracks": int(count)}


# --- giving -----------------------------------------------------------------------------------


class _Asks(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bucket: int | None = Field(default=None, ge=0, le=255)
    want: list[str] | None = Field(default=None, max_length=PAGE)
    models: dict[str, str] = Field(default_factory=dict, max_length=8)


async def give(
    db: AsyncSession,
    me: OurKey,
    data_dir: Path,
    *,
    method: str,
    path: str,
    query: str,
    body: bytes,
    headers: dict[str, str],
    now: float | None = None,
) -> dict[str, Any]:
    """A server of the open network asks which recordings of a bucket this one has analysed,
    or for the analysis of some. BadSignature, Busy, Stopped, NotGiven, or ValueError (not
    such a request). The caller commits (what was given, against the budget)."""
    signer, said = await open_network.asker(
        db, me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        asks = _Asks.model_validate(said)
    except ValidationError as exc:
        raise ValueError("not a request for analysis") from exc
    if (asks.bucket is None) == (asks.want is None):
        raise ValueError("a bucket, or recordings")
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    own = await own_library.find(db)
    offer = await on_offer(db, data_dir)
    if own is None or offer is None:
        raise NotGiven
    room, until = await open_network.left_for(db, row)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, FOLLOWS, at, "analysis") and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    out: dict[str, Any] = {"version": offer["version"], "models": offer["models"]}
    analysed = _own_analysed(own).subquery()
    if asks.bucket is not None:
        rows = await db.execute(
            select(analysed.c.mbid, Track.duration_ms)
            .join(Track, (Track.library_id == own.id) & (Track.item_key == analysed.c.key))
            .where(
                func.get_byte(func.sha256(func.convert_to(analysed.c.mbid, "UTF8")), 0)
                == asks.bucket
            )
            .order_by(analysed.c.mbid)
            .limit(LISTED)
        )
        out["items"] = [[mbid, round((ms or 0) / 1000, 1)] for mbid, ms in rows]
        await open_network.spend(db, len(json.dumps(out)))
        return out
    wanted = [mbid for mbid in asks.want or [] if isinstance(mbid, str)][:PAGE]
    out["items"] = await analysis_of(db, data_dir, own, offer["models"], wanted, asks.models)
    await open_network.spend(db, len(json.dumps(out)))
    return out


async def analysis_of(
    db: AsyncSession,
    data_dir: Path,
    own: Library,
    models: dict[str, str],
    wanted: list[str],
    going_by: dict[str, str],
) -> list[dict[str, Any]]:
    """Our own analyser's analysis of the recordings wanted (those it has heard), as it's
    given: with the numbers of the kinds whose model (of `models`, ours) is the one the
    asker goes by, or of every kind when it names none. Also for paired servers
    (humpback.federation.friends_analysis)."""
    analysed = _own_analysed(own).subquery()
    found_rows = (
        await db.execute(
            select(analysed.c.mbid, Track.duration_ms, TrackAnalysis)
            .join(Track, (Track.library_id == own.id) & (Track.item_key == analysed.c.key))
            .join(
                TrackAnalysis,
                (TrackAnalysis.library_id == own.id) & (TrackAnalysis.item_key == analysed.c.key),
            )
            .where(analysed.c.mbid.in_(wanted[:PAGE]))
        )
    ).all()
    kinds = [
        kind
        for kind in KINDS
        if kind in models and going_by.get(kind, models[kind]) == models[kind]
    ]
    audio_ids = [found.audio_id for _, _, found in found_rows]
    numbers = {
        kind: await work_pool.quick(sonic_file.raw, data_dir, kind, audio_ids) for kind in kinds
    }
    return [
        {
            "id": mbid,
            "audio_id": found.audio_id,
            "seconds": round((ms or 0) / 1000, 1),
            "measures": found.measures,
            "styles": found.styles,
            "numbers": {
                kind: base64.b64encode(numbers[kind][found.audio_id]).decode()
                for kind in kinds
                if found.audio_id in numbers[kind]
            },
        }
        for mbid, ms, found in found_rows
    ]


# --- asking -----------------------------------------------------------------------------------


class _Listed(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: int = Field(ge=1, le=1_000_000)
    models: dict[str, str] = Field(max_length=8)
    items: list[tuple[str, float]] = Field(max_length=LISTED)


class _Analysed(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(pattern=_MBID)
    audio_id: str = Field(pattern=analysis._AUDIO)
    seconds: float = Field(ge=0, le=100_000)
    measures: dict[str, float | str] = Field(default_factory=dict, max_length=200)
    styles: list[tuple[str, float]] = Field(default_factory=list, max_length=20)
    numbers: dict[str, str] = Field(default_factory=dict, max_length=len(KINDS))


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: int = Field(ge=1, le=1_000_000)
    models: dict[str, str] = Field(max_length=8)
    items: list[_Analysed] = Field(max_length=PAGE)


async def _post(
    http: httpx.AsyncClient,
    settings: Settings,
    us: dict[str, str],
    me: OurKey,
    server: OpenServer,
    said: dict[str, Any],
    at_most: int,
) -> bytes | None:
    body = json.dumps({**us, **said}).encode()
    headers = signing.sign(me.private, me.id, method="POST", path=PATH, body=body, to=server.key_id)
    try:
        got = await http.post(
            f"{server.address}{PATH}",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        return None
    if got.status_code != 200 or len(got.content) > at_most:
        return None
    return got.content


async def wanted(db: AsyncSession, own: Library) -> dict[str, tuple[list[int], float | None]]:
    """Our own files' tracks nothing has analysed yet, by recording: their keys here and
    the length (seconds) of one of them."""
    analysed = select(TrackAnalysis.item_key).where(TrackAnalysis.library_id == own.id)
    out: dict[str, tuple[list[int], float | None]] = {}
    for mbid, key, ms in await db.execute(
        select(Track.mbid, Track.item_key, Track.duration_ms).where(
            Track.library_id == own.id,
            Track.section_key == own_library.SECTION,
            Track.mbid.is_not(None),
            Track.item_key.not_in(analysed),
        )
    ):
        have = out.setdefault(str(mbid), ([], ms / 1000 if ms else None))
        have[0].append(key)
    return out


def _offered(record: str | None) -> tuple[int, dict[str, str]] | None:
    """What a server's record of itself says it has analysed: (version, models)."""
    if not record:
        return None
    try:
        said = json.loads(record).get("analysis")
        version = int(said["version"])
        models = {str(k): str(v) for k, v in dict(said["models"]).items()}
    except ValueError, KeyError, TypeError, AttributeError:
        return None
    return (version, models) if version > 0 and models else None


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> int:
    """After meeting a neighbour with standing here that says it has analysis by the models
    this server goes by: ask which recordings of one bucket it has, and for the analysis of
    those wanted here. Returns how many tracks got one. The caller commits."""
    from humpback.db.models import CensusRecord

    now = utcnow()
    if server.stopped_at is not None or not standing.has_standing(server, now):
        return 0
    if not (await switches(db))["take"] or not (await worth_taking(db))[0]:
        return 0
    if await db.scalar(select(Peer.id).where(Peer.key_id == server.key_id)) is not None:
        return 0  # (a paired server gives it as one: humpback.federation.friends_analysis)
    own = await own_library.find(db)
    record = await db.get(CensusRecord, server.key_id)
    offered = _offered(record.body if record is not None else None)
    if own is None or offered is None:
        return 0
    version, models = await ours(db, settings.data_dir, own)
    first = KINDS[0]
    if version and (offered[0] != version or offered[1].get(first) != models.get(first)):
        return 0  # (analysed another way than what this server goes by)
    want = await wanted(db, own)
    if not want:
        return 0
    asked: dict[str, Any] = dict(server.asked or {})
    again = now - dt.timedelta(days=AGAIN_DAYS)

    def due(b: int) -> bool:
        had = asked.get(f"a{b}")
        try:
            return had is None or dt.datetime.fromisoformat(str(had)) < again
        except ValueError:
            return True

    by_bucket: dict[int, list[str]] = {}
    for mbid in want:
        by_bucket.setdefault(bucket(mbid), []).append(mbid)
    open_ = [b for b in by_bucket if due(b)]
    if not open_:
        return 0
    which = max(open_, key=lambda b: (len(by_bucket[b]), rng.random()))
    us = await open_network.us(db, settings, me)
    listed = await _post(http, settings, us, me, server, {"bucket": which}, LIST_AT_MOST)
    if listed is None:
        return 0
    try:
        there = _Listed.model_validate_json(listed)
    except ValidationError:
        asked[f"a{which}"] = now.isoformat()
        server.asked = asked
        return 0
    if version and (there.version != version or there.models.get(first) != models.get(first)):
        return 0
    # Those it has that are wanted here, and are of about the length ours is.
    ask = []
    for mbid, seconds in there.items:
        mine = want.get(mbid)
        if mine is None:
            continue
        if mine[1] is not None and seconds and abs(mine[1] - seconds) > CLOSE_S:
            continue
        ask.append(mbid)
    # (What this server gave before and is still held isn't asked for again.)
    held = set(
        await db.scalars(
            select(NetworkAnalysisOffer.item_key).where(
                NetworkAnalysisOffer.library_id == own.id,
                NetworkAnalysisOffer.key_id == server.key_id,
            )
        )
    )
    ask = [mbid for mbid in ask if not set(want[mbid][0]) <= held]
    going_by = {kind: models[kind] for kind in KINDS if kind in models} if version else {}
    kept = 0
    done = 0
    for start in range(0, min(len(ask), A_MEETING * PAGE), PAGE):
        part = ask[start : start + PAGE]
        answer = await _post(
            http, settings, us, me, server, {"want": part, "models": going_by}, READ_AT_MOST
        )
        if answer is None:
            break
        try:
            given = _Given.model_validate_json(answer)
        except ValidationError:
            break
        if given.version != there.version or given.models != there.models:
            break
        await _keep(db, settings.data_dir, own, server.key_id, given, set(part), want, going_by)
        kept += await agree(db, settings.data_dir, own)
        done = start + len(part)
        if not version:
            # Nothing of our own to go by: this server's way of analysing is ours from now.
            version = given.version
            going_by = {kind: given.models[kind] for kind in KINDS if kind in given.models}
            await put_instance_value(db, ADOPTED_KEY, {"version": version, "models": going_by})
    if done >= len(ask):
        asked[f"a{which}"] = now.isoformat()  # (all it has of the bucket has been asked for)
    server.asked = asked
    return kept


async def _keep(
    db: AsyncSession,
    data_dir: Path,
    own: Library,
    given_by: str,
    given: _Given,
    asked: set[str],
    want: dict[str, tuple[list[int], float | None]],
    going_by: dict[str, str],
) -> int:
    rows: list[dict[str, Any]] = []
    numbers: list[tuple[str, str, str, bytes]] = []
    for item in given.items:
        if item.id not in asked or item.id not in want:
            continue  # (not what was asked for)
        asked.discard(item.id)
        keys_here, seconds = want[item.id]
        if seconds is not None and item.seconds and abs(seconds - item.seconds) > CLOSE_S:
            continue
        mine = [
            (kind, data)
            for kind, data in analysis._numbers(item.numbers)
            if kind in given.models and going_by.get(kind, given.models[kind]) == given.models[kind]
        ]
        if KINDS[0] not in {kind for kind, _ in mine}:
            continue  # (nothing to tell what sounds alike by: not worth a row)
        held_as = _held_as(given_by, item.audio_id)
        numbers.extend((held_as, kind, given.models[kind], data) for kind, data in mine)
        for key in keys_here:
            rows.append(
                {
                    "library_id": own.id,
                    "item_key": key,
                    "key_id": given_by,
                    "audio_id": item.audio_id,
                    "measures": analysis._measures(item.measures),
                    "styles": [[style[:200], round(score, 4)] for style, score in item.styles][
                        : sonic_file.STYLES_KEPT
                    ],
                }
            )
    if not rows:
        return 0
    await asyncio.to_thread(sonic_file.network_write, sonic_file.network_file(data_dir), numbers)
    await db.execute(insert(NetworkAnalysisOffer).values(rows).on_conflict_do_nothing())
    await db.flush()
    return len(rows)


def _held_as(key_id: str, audio_id: str) -> str:
    """What a giver's numbers are kept under until they're believed: the giver's own key
    (a paired server's: humpback.federation.friends.giver) with the audio id, so no
    server's numbers can take the place of another's."""
    return f"{key_id}|{audio_id}"


async def has_own(db: AsyncSession, own: Library) -> bool:
    """Whether this server's own analyser has analysed any of its music."""
    found = await db.get(SonicImport, own.id)
    return bool(found is not None and found.matched and found.analysis_version)


def _cosine(a: Any, b: Any) -> float:
    if a.shape != b.shape:
        return 0.0
    size = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b) / size if size else 0.0


async def agree(db: AsyncSession, data_dir: Path, own: Library) -> int:
    """Believe what's held where it can be: what a paired server this server takes the
    analysis from gave (an admin chose to trust it, and it's checked once our analyser has
    the track, where there is one); else with an analysis of our own, any one giver with
    standing (checked the same way); with none, the numbers most like the others' where
    givers with standing on `standing.AGREE` unrelated networks gave numbers alike. Returns
    how many tracks got an analysis. The caller commits."""
    offers = list(
        await db.scalars(
            select(NetworkAnalysisOffer)
            .where(NetworkAnalysisOffer.library_id == own.id)
            .order_by(NetworkAnalysisOffer.item_key, NetworkAnalysisOffer.got_at)
        )
    )
    if not offers:
        return 0
    now = utcnow()
    givers = {
        s.key_id: s
        for s in await db.scalars(
            select(OpenServer).where(OpenServer.key_id.in_({o.key_id for o in offers}))
        )
        if standing.has_standing(s, now)
    }
    paired = await friends.trusted(db, friends.ANALYSIS, {o.key_id for o in offers})
    need = 1 if await has_own(db, own) else NETWORKS
    nets = await standing.unrelated(givers.values()) if need > 1 else {}
    by_track: dict[int, list[NetworkAnalysisOffer]] = {}
    for offer in offers:
        if offer.key_id in givers or offer.key_id in paired:
            by_track.setdefault(offer.item_key, []).append(offer)
    file = sonic_file.network_file(data_dir)
    numbers: dict[str, tuple[str, Any]] = {}
    if need > 1:
        ids = [_held_as(o.key_id, o.audio_id) for held in by_track.values() for o in held]
        numbers = await asyncio.to_thread(sonic_file.network_numbers, file, KINDS[0], ids)
    done = 0
    for item_key, held in by_track.items():
        chosen: NetworkAnalysisOffer | None = None
        if friendly := [one for one in held if one.key_id in paired]:
            chosen = friendly[0]
        elif need == 1:
            chosen = held[0]
        elif len({nets.get(o.key_id) for o in held} - {None}) >= need:
            best = 0.0
            for one in held:
                mine = numbers.get(_held_as(one.key_id, one.audio_id))
                if mine is None:
                    continue
                alike: dict[str, float] = {}
                for other in held:
                    theirs = numbers.get(_held_as(other.key_id, other.audio_id))
                    net = nets.get(other.key_id)
                    if theirs is None or net is None or theirs[0] != mine[0]:
                        continue
                    near = _cosine(mine[1], theirs[1])
                    if near >= ALIKE:
                        alike[net] = max(alike.get(net, 0.0), near)
                if len(alike) >= need and sum(alike.values()) / len(alike) > best:
                    best, chosen = sum(alike.values()) / len(alike), one
        if chosen is None:
            continue
        analysed = await db.get(TrackAnalysis, (own.id, item_key))
        if analysed is None:
            # (Under the audio's own id from now on, as our own numbers are.)
            await asyncio.to_thread(
                sonic_file.network_rename,
                file,
                _held_as(chosen.key_id, chosen.audio_id),
                chosen.audio_id,
            )
            db.add(
                TrackAnalysis(
                    library_id=own.id,
                    item_key=item_key,
                    audio_id=chosen.audio_id,
                    measures=chosen.measures,
                    styles=chosen.styles,
                )
            )
            db.add(
                NetworkAnalysis(
                    library_id=own.id,
                    item_key=item_key,
                    key_id=chosen.key_id,
                    audio_id=chosen.audio_id,
                )
            )
            done += 1
        # (Believed, or analysed here meanwhile: what was held for the track goes.)
        await db.execute(
            delete(NetworkAnalysisOffer).where(
                NetworkAnalysisOffer.library_id == own.id,
                NetworkAnalysisOffer.item_key == item_key,
            )
        )
    if done:
        await db.execute(
            insert(SonicImport)
            .values(library_id=own.id, imported_at=utcnow())
            .on_conflict_do_nothing()
        )
    await db.flush()
    if done or need == 1:
        await _tidy_numbers(db, data_dir, own.id)
    return done


# --- once our own analyser has heard a track ---------------------------------------------------


def _judge(mine: Any, given: Any, others: Any) -> bool | None:
    """Whether numbers a server gave for a track are right, going by our own for it: True
    when hardly any other track of ours is more like it than they are, False when half of
    them are (the numbers are of some other music), None in between."""

    def unit(v: Any) -> Any:
        v = np.asarray(v, dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)

    if len(others) < LEAST_OTHERS or np.shape(given) != np.shape(mine):
        return None
    alike = float(unit(given) @ unit(mine))
    more = float(np.mean(unit(others) @ unit(mine) > alike))
    return True if more <= RIGHT else False if more >= WRONG else None


async def check(db: AsyncSession, data_dir: Path, library_id: int, analysed: dict[int, str]) -> int:
    """Tracks our own analyser has now heard (key → their audio here) that a server of the
    open network or a paired server gave an analysis for: the given numbers are held up
    against ours, counted for or against the server, and let go. Returns how many were
    mismatches. Called by the hourly look, after the numbers are copied out; the caller
    commits."""
    given = [
        row
        for row in await db.scalars(
            select(NetworkAnalysis).where(NetworkAnalysis.library_id == library_id)
        )
        if row.item_key in analysed
    ]
    if not given:
        return 0
    kind = KINDS[0]
    model = (await asyncio.to_thread(sonic_file.models, data_dir))["models"].get(kind)
    file = sonic_file.network_file(data_dir)
    theirs = await asyncio.to_thread(
        sonic_file.network_numbers, file, kind, sorted({row.audio_id for row in given})
    )
    own_ids = sorted({analysed[row.item_key] for row in given})
    # (Other tracks our own analyser has heard, to hold what was given up against.)
    heard = sorted(set(analysed.values()))
    sample = random.Random(len(heard)).sample(heard, min(len(heard), OTHERS + 5))  # noqa: S311
    numbers = await asyncio.to_thread(sonic_file.vectors, data_dir, kind, own_ids + sample)
    now = utcnow()
    wrong = 0
    servers: dict[str, OpenServer | None] = {}
    pairings: dict[str, PeerExchange | None] = {}
    stopped: set[str] = set()
    for row in given:
        own_audio = analysed[row.item_key]
        await db.delete(row)
        server: OpenServer | None = None
        pairing: PeerExchange | None = None
        if (peer_id := friends.peer_of(row.key_id)) is not None:
            if row.key_id not in pairings:
                pairings[row.key_id] = await db.get(PeerExchange, (peer_id, friends.ANALYSIS))
            pairing = pairings[row.key_id]
            if pairing is None or pairing.stopped_at is not None:
                continue
        else:
            if row.key_id not in servers:
                servers[row.key_id] = await db.get(OpenServer, row.key_id)
            server = servers[row.key_id]
            if server is None or server.stopped_at is not None:
                continue
        had = theirs.get(row.audio_id)
        mine = numbers.get(own_audio)
        if had is None or mine is None:
            continue
        if had[0] != model:
            continue  # (by another model than the one gone by: nothing to hold it against)
        others = [numbers[a] for a in sample if a in numbers and a != own_audio][:OTHERS]
        right = _judge(mine, had[1], np.stack(others) if others else np.zeros((0, len(mine))))
        if right is None:
            continue
        if pairing is not None:
            pairing.checked += 1
            if right:
                continue
            wrong += 1
            # (Taken out once the rest has been looked at: the rows are still being let go.)
            evidence = {"track": row.item_key, "audio_id": row.audio_id}
            if friends.found_wrong(pairing, evidence, now):
                stopped.add(row.key_id)
            continue
        assert server is not None
        server.checked += 1
        if right:
            if server.ok_since is None:
                server.ok_since = now
            continue
        wrong += 1
        # (A server stopped for it has all it gave taken out: standing.stop.)
        await standing.found_wrong(
            db,
            server,
            {"key": f"analysis:{row.audio_id}", "said": "numbers", "found": "not this track's"},
            now,
        )
    await db.flush()
    for given_by in sorted(stopped):
        log.warning("Analysis from paired server %s stopped: too much of it was wrong", given_by)
        await forget(db, data_dir, given_by)
    await _tidy_numbers(db, data_dir, library_id)
    return wrong


async def _tidy_numbers(db: AsyncSession, data_dir: Path, library_id: int) -> None:
    """Numbers in the network's file that no track goes by any more are taken out."""
    file = sonic_file.network_file(data_dir)
    if not file.exists():
        return
    have = await asyncio.to_thread(sonic_file.peer_has, file)
    held = set().union(*have.values()) if have else set()
    used = set(
        await db.scalars(
            select(NetworkAnalysis.audio_id).where(NetworkAnalysis.library_id == library_id)
        )
    )
    used |= {
        _held_as(key_id, audio_id)
        for key_id, audio_id in await db.execute(
            select(NetworkAnalysisOffer.key_id, NetworkAnalysisOffer.audio_id).where(
                NetworkAnalysisOffer.library_id == library_id
            )
        )
    }
    await asyncio.to_thread(sonic_file.network_drop, file, sorted(held - used))


async def forget(db: AsyncSession, data_dir: Path, key_id: str | None = None) -> int:
    """Take out what a server gave (it was stopped, or a paired server's is no longer
    taken), or with no server what all of the open network's servers gave: the tracks are
    as if never analysed, until our own analyser or another server has them. The caller
    commits."""
    held = delete(NetworkAnalysisOffer)
    await db.execute(
        held.where(NetworkAnalysisOffer.key_id == key_id)
        if key_id
        else held.where(~NetworkAnalysisOffer.key_id.startswith(friends.GIVER))
    )
    which = select(NetworkAnalysis.library_id, NetworkAnalysis.item_key)
    if key_id is not None:
        which = which.where(NetworkAnalysis.key_id == key_id)
    else:
        which = which.where(~NetworkAnalysis.key_id.startswith(friends.GIVER))
    rows = (await db.execute(which)).all()
    by_server: dict[int, list[int]] = {}
    for library_id, key in rows:
        by_server.setdefault(library_id, []).append(key)
    for library_id, keys_ in by_server.items():
        for start in range(0, len(keys_), 5000):
            part = keys_[start : start + 5000]
            await db.execute(
                delete(TrackAnalysis).where(
                    TrackAnalysis.library_id == library_id, TrackAnalysis.item_key.in_(part)
                )
            )
            await db.execute(
                delete(NetworkAnalysis).where(
                    NetworkAnalysis.library_id == library_id, NetworkAnalysis.item_key.in_(part)
                )
            )
        await db.flush()
        await _tidy_numbers(db, data_dir, library_id)
    return len(rows)


async def tidy(db: AsyncSession, data_dir: Path) -> None:
    """What was given for tracks that are no longer in the library goes. The caller commits."""
    gone = (
        await db.execute(
            select(NetworkAnalysis.library_id, NetworkAnalysis.item_key)
            .outerjoin(
                Track,
                (Track.library_id == NetworkAnalysis.library_id)
                & (Track.item_key == NetworkAnalysis.item_key),
            )
            .where(Track.item_key.is_(None))
        )
    ).all()
    for library_id, key in gone:
        await db.execute(
            delete(TrackAnalysis).where(
                TrackAnalysis.library_id == library_id, TrackAnalysis.item_key == key
            )
        )
        await db.execute(
            delete(NetworkAnalysis).where(
                NetworkAnalysis.library_id == library_id, NetworkAnalysis.item_key == key
            )
        )
    if gone:
        await db.flush()
        for library_id in {library_id for library_id, _ in gone}:
            await _tidy_numbers(db, data_dir, library_id)


# --- for the card -----------------------------------------------------------------------------


async def overview(db: AsyncSession, data_dir: Path) -> dict[str, Any]:
    """The switches, what this server has been given and what's on offer among the servers
    with standing here: for each way of analysing (version and models), how many servers
    and how many recordings."""
    from humpback.db.models import CensusRecord
    from humpback.federation import census

    now = utcnow()
    own = await own_library.find(db)
    version, models = await ours(db, data_dir, own) if own is not None else (0, {})
    trusted = {
        s.key_id for s in await db.scalars(select(OpenServer)) if standing.has_standing(s, now)
    }
    offers: dict[str, dict[str, Any]] = {}
    for row in await db.scalars(
        select(CensusRecord).where(CensusRecord.made_at >= now - census.FRESH)
    ):
        if row.key_id not in trusted or (found := _offered(row.body)) is None:
            continue
        try:
            tracks = int(json.loads(row.body)["analysis"].get("tracks") or 0)
        except ValueError, KeyError, TypeError, AttributeError:
            tracks = 0
        name = json.dumps([found[0], sorted(found[1].items())])
        offer = offers.setdefault(
            name,
            {
                "version": found[0],
                "models": found[1],
                "servers": 0,
                "tracks": 0,
                "ours": bool(version)
                and found[0] == version
                and found[1].get(KINDS[0]) == models.get(KINDS[0]),
            },
        )
        offer["servers"] += 1
        offer["tracks"] += max(0, min(tracks, 100_000_000))
    taken = (
        await db.scalar(
            select(func.count())
            .select_from(NetworkAnalysis)
            .where(~NetworkAnalysis.key_id.startswith(friends.GIVER))
        )
        or 0
    )
    worth, seconds = await worth_taking(db)
    wanting = len(await wanted(db, own)) if own is not None and worth else 0
    return {
        **await switches(db),
        "offered": worth,
        "seconds_a_track": round(seconds, 2) if seconds is not None else None,
        "version": version,
        "models": models,
        "taken": int(taken),
        "wanted": wanting,
        "offers": sorted(offers.values(), key=lambda o: (-o["servers"], -o["tracks"])),
    }
