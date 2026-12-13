"""What listeners have taught the dials, shared over the open network.

The two dials every server has (soft to heavy, calm to energetic: humpback.sonic_rounds) are
taught by listening rounds: which of two tracks is heavier. The answers are about one
library's tracks, which another library mostly doesn't have, so they aren't what travels.
What does is what they taught: the dial's **direction in a model's numbers** (CLAP's), the
same for any track analysed by the same model. A server gives the direction its own
listeners taught, as a unit vector, once the dial agrees well enough with answers it wasn't
taught with; never one that leans on what it took from the network.

A direction is used here only where servers with standing on several unrelated networks
(standing.AGREE) point about the same way (ALIKE: the cosine with their middle direction);
then it's their mean. It's never more than a start: a dial with too few answers here goes
by it as a first guess (before the words at its ends), and one with answers tries it as one
more way, scored by those answers, used only while nothing taught here does better.

It goes by the same two switches as the sound analysis (humpback.federation.open_analysis).
What a paired server gives comes first (humpback.federation.friends_dials).
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library, sonic_file, sonic_rounds
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import NetworkDial, OpenServer, Peer, SonicImport
from humpback.db.models.base import utcnow
from humpback.federation import keys, open_analysis, open_network, signing, standing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/dials"
KIND = "dials"
KEPT_KEY = "open_dials.agreed"  # what the servers agree on, worked out hourly
KIND_OF_NUMBERS = "clap"  # the model's numbers a direction is in
GIVE_FROM = 0.7  # how well a dial must agree with held-back answers before it's given
TAKE_FROM = 0.6  # ...and the least a given one may say of itself to be kept
ALIKE = 0.5  # how alike (cosine) a network's direction must be to the middle one to agree
AGAIN_DAYS = 7  # before the same server is asked again
DIMS = (16, 4096)  # how many numbers a direction may have
READ_AT_MOST = 200_000


def _b64(vector: Any) -> str:
    return base64.b64encode(np.asarray(vector, "<f4").tobytes()).decode()


def _unb64(text: str) -> Any:
    raw = base64.b64decode(text, validate=True)
    if len(raw) % 4:
        raise ValueError("not float32s")
    return np.frombuffer(raw, "<f4").astype(np.float64)


def unit(vector: Any) -> Any | None:
    """The vector at length one; None when it can't be (nothing, or not finite numbers)."""
    found = np.asarray(vector, np.float64)
    size = float(np.linalg.norm(found)) if found.size else 0.0
    if not math.isfinite(size) or size == 0.0:
        return None
    return found / size


def model(data_dir: Path) -> str | None:
    """The model whose numbers this server's dials go by: the one CLAP's numbers are from."""
    return (sonic_file.models(data_dir).get("models") or {}).get(KIND_OF_NUMBERS)


# --- what this server has taught -------------------------------------------------------------


def own_word(known: sonic_rounds.Dial, model_: str | None) -> dict[str, Any] | None:
    """What this server would give of a dial as its listeners taught it (humpback.sonic_dials
    keeps it): the direction by CLAP's numbers alone, taught only by answers given here."""
    if model_ is None or known.guess or known.clap is None or known.decided < sonic_rounds.LEAST:
        return None
    agreement, weights = known.clap
    direction = unit(weights)
    if direction is None or agreement < GIVE_FROM:
        return None
    return {
        "model": model_,
        "answers": known.decided,
        "agreement": round(float(agreement), 4),
        "direction": _b64(direction),
    }


async def _own(db: AsyncSession) -> list[list[Any]]:
    own = await own_library.find(db)
    if own is None:
        return []
    state = await db.get(SonicImport, own.id)
    out = []
    for dial in sonic_rounds.DIALS:
        given = ((state.dials if state else {}) or {}).get(dial, {}).get("given")
        if isinstance(given, dict):
            out.append(
                [dial, given["model"], given["answers"], given["agreement"], given["direction"]]
            )
    return out


# --- giving -----------------------------------------------------------------------------------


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
    """A server of the open network asks what this one's listeners taught the dials.
    BadSignature, Busy, Stopped or open_analysis.NotGiven. The caller commits."""
    signer, _ = open_network.asker(
        me, method=method, path=path, query=query, body=body, headers=headers
    )
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    if not (await open_analysis.switches(db))["give"]:
        raise open_analysis.NotGiven
    room, until = await open_network.left_today(db)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, 1, at, KIND) and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    out = {"items": await _own(db)}
    await open_network.spend(db, len(json.dumps(out)))
    return out


# --- asking -----------------------------------------------------------------------------------


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[tuple[str, str, int, float, str]] = Field(max_length=16)


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
) -> int:
    """After meeting a neighbour with standing here: ask it, once a week, what its
    listeners taught the dials, and keep what's in this server's model. Returns how many
    were kept. The caller commits."""
    now = utcnow()
    if server.stopped_at is not None or not standing.has_standing(server, now):
        return 0
    if not (await open_analysis.switches(db))["take"]:
        return 0
    if await db.scalar(select(Peer.id).where(Peer.key_id == server.key_id)) is not None:
        return 0
    ours = model(settings.data_dir)
    if ours is None:
        return 0  # (no numbers here to go by a direction with)
    asked: dict[str, Any] = dict(server.asked or {})
    try:
        had = asked.get("d")
        if had is not None and dt.datetime.fromisoformat(str(had)) > now - dt.timedelta(
            days=AGAIN_DAYS
        ):
            return 0
    except ValueError:
        pass
    name = await keys.name(db, settings)
    body = json.dumps(
        {"name": name, "address": settings.app_url, "key": signing.b64(me.public)}
    ).encode()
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
        return 0  # (busy: asked at a later meeting)
    asked["d"] = now.isoformat()
    server.asked = asked
    if got.status_code != 200 or len(got.content) > READ_AT_MOST:
        return 0
    try:
        given = _Given.model_validate_json(got.content)
    except ValidationError:
        return 0
    rows: dict[str, dict[str, Any]] = {}
    for dial, model_, answers, agreement, encoded in given.items:
        if dial not in sonic_rounds.DIALS or model_ != ours:
            continue
        if not sonic_rounds.LEAST <= answers <= 10**7 or not TAKE_FROM <= agreement <= 1:
            continue
        try:
            found = _unb64(encoded)
        except ValueError:
            continue
        direction = unit(found) if DIMS[0] <= len(found) <= DIMS[1] else None
        if direction is None:
            continue
        rows[dial] = {
            "dial": dial, "model": model_, "server": server.key_id, "answers": answers,
            "agreement": round(agreement, 4), "got_at": now,
            "direction": [round(float(x), 6) for x in direction],
        }  # fmt: skip
    # What it said before is replaced by what it says now.
    await db.execute(delete(NetworkDial).where(NetworkDial.server == server.key_id))
    for values in rows.values():
        db.add(NetworkDial(**values))
    await db.flush()
    return len(rows)


# --- agreeing ---------------------------------------------------------------------------------


def middle(by_network: dict[str, list[Any]]) -> tuple[Any, int] | None:
    """The direction servers agree on, from what each network's servers say: each network's
    is the mean of its servers', the networks within ALIKE of the mean of all agree, and
    when they're AGREE or more the result is their mean (and how many). Else None."""
    nets = [
        d for d in (unit(np.mean(vs, axis=0)) for vs in by_network.values() if vs) if d is not None
    ]
    if len(nets) < standing.AGREE:
        return None
    reference = unit(np.mean(nets, axis=0))
    if reference is None:
        return None
    near = [d for d in nets if float(d @ reference) >= ALIKE]
    found = unit(np.mean(near, axis=0)) if len(near) >= standing.AGREE else None
    return (found, len(near)) if found is not None else None


async def apply(db: AsyncSession, data_dir: Path, now: dt.datetime | None = None) -> int:
    """Work out what servers with standing agree on, for this server's model, and keep it
    for the dials to go by. Returns how many dials have a direction. The caller commits."""
    now = now or utcnow()
    ours = model(data_dir)
    kept: dict[str, Any] = {}
    if ours is not None and (await open_analysis.switches(db))["take"]:
        servers = {
            s.key_id: s
            for s in await db.scalars(select(OpenServer).where(OpenServer.stopped_at.is_(None)))
            if standing.has_standing(s, now)
        }
        rows = list(
            await db.scalars(
                select(NetworkDial).where(
                    NetworkDial.model == ours, NetworkDial.server.in_(list(servers))
                )
            )
        )
        nets = await standing.unrelated(servers.values()) if rows else {}
        for dial in sonic_rounds.DIALS:
            by_network: dict[str, list[Any]] = {}
            for row in rows:
                net = nets.get(row.server)
                if (
                    row.dial == dial
                    and net is not None
                    and len(row.direction) == len(rows[0].direction)
                ):
                    by_network.setdefault(net, []).append(np.asarray(row.direction, np.float64))
            found = middle(by_network)
            if found is not None:
                kept[dial] = {
                    "model": ours,
                    "networks": found[1],
                    "direction": [round(float(x), 6) for x in found[0]],
                }
    before = await get_instance_value(db, KEPT_KEY)
    if before != kept:
        await put_instance_value(db, KEPT_KEY, kept)
    return len(kept)


async def agreed(db: AsyncSession) -> dict[str, Any]:
    kept = await get_instance_value(db, KEPT_KEY)
    return kept if isinstance(kept, dict) else {}


async def direction(db: AsyncSession, data_dir: Path, dial: str) -> Any | None:
    """The direction from elsewhere a dial may go by, in this server's model: what paired
    servers it's taken from give (humpback.federation.friends_dials), else what the network
    agrees on (when taking from it is on). None when there's none."""
    if dial not in sonic_rounds.DIALS:
        return None
    from humpback.federation import friends_dials

    paired = await friends_dials.direction(db, data_dir, dial)
    if paired is not None:
        return paired
    if not (await open_analysis.switches(db))["take"]:
        return None
    found = (await agreed(db)).get(dial)
    if not isinstance(found, dict) or found.get("model") != model(data_dir):
        return None
    return unit(found.get("direction") or [])


def digest(vector: Any | None) -> str | None:
    """A short name for a direction, so the dials notice when it changes."""
    if vector is None:
        return None
    return hashlib.sha256(np.asarray(vector, "<f4").tobytes()).hexdigest()[:16]


async def overview(db: AsyncSession) -> dict[str, Any]:
    """For the card: which dials this server gives, how many servers said something of
    each, and which go by the network's agreement."""
    given = [item[0] for item in await _own(db)]
    said: dict[str, int] = {}
    for dial in await db.scalars(select(NetworkDial.dial)):
        said[dial] = said.get(dial, 0) + 1
    found = await agreed(db)
    return {
        "dials_given": given,
        "dials_said": said,
        "dials_agreed": {dial: int(one.get("networks") or 0) for dial, one in found.items()},
    }
