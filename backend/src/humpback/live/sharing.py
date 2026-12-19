"""Gigs a person adds themselves, and what each person shares with other servers.

**Their own gigs.** Anyone can add a gig by hand: who plays, when and where. It's kept as
any other gig (`live_shows`, source `own`), linked to their library's artists by name, and
no refresh touches it.

**Sharing is each person's choice,** twice over: by source ("share the gigs I add
myself") and gig by gig, which wins. Nothing is shared until they say so. What's shared
goes out in this server's signed record (humpback.federation.gigs), with nothing of who
shared it.

**Any source can be shared: it's the person's call.** A gig service's listings come under
that service's terms, and none of the three Humpback asks allows passing them on (read 11
December 2026). A person is told so where they choose (`Source.caution`), and may share
them all the same. The one thing never shared is what other servers shared: it's on the
network already, under the name of the server that gave it.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import LiveSettings, LiveSharing, LiveShow
from humpback.live.geocode import distance_km
from humpback.live.refresh import Matcher, listened_artists, web_link

OWN = "own"
CALENDAR = "calendar"
NETWORK = "network"


@dataclass(frozen=True)
class Source:
    name: str
    may_share: bool
    why: str  # what a person is told about sharing it
    caution: bool = False  # sharing it goes against the source's terms: said, not stopped


SOURCES: tuple[Source, ...] = (
    Source(OWN, True, "Gigs you added yourself."),
    Source(CALENDAR, True, "Gigs from your calendar links."),
    Source(
        "jambase", True, "Gigs found by JamBase. Its terms don't allow passing listings on.", True
    ),
    Source(
        "ticketmaster",
        True,
        "Gigs found by Ticketmaster. Its terms don't allow passing listings on.",
        True,
    ),
    Source(
        "datathistle",
        True,
        "Gigs found by Data Thistle. Its terms don't allow passing listings on, or keeping"
        " them more than a day.",
        True,
    ),
    Source(NETWORK, False, "Shared by other servers: on the network already, not passed on."),
)
BY_NAME = {source.name: source for source in SOURCES}
MAY_SHARE = frozenset(source.name for source in SOURCES if source.may_share)


class NotTheirs(Exception):
    """There's no such gig of this person's, or it isn't one they added."""


class MayNotShare(Exception):
    """It came from another server (or from no source there is): not passed on."""


async def choices(db: AsyncSession, user_id: int) -> LiveSharing:
    """A person's choices (the row is made when they first have any; not committed)."""
    found = await db.get(LiveSharing, user_id)
    if found is None:
        found = LiveSharing(user_id=user_id, sources=[], from_network=True)
        db.add(found)
        await db.flush()
    return found


async def choose(
    db: AsyncSession, user_id: int, sources: list[str], from_network: bool
) -> LiveSharing:
    """Set which sources' gigs a person shares, and whether they see other servers' gigs."""
    refused = [name for name in sources if name not in MAY_SHARE]
    if refused:
        raise MayNotShare(BY_NAME[refused[0]].why if refused[0] in BY_NAME else refused[0])
    found = await choices(db, user_id)
    found.sources = [source.name for source in SOURCES if source.name in sources]
    found.from_network = from_network
    return found


def is_shared(show: LiveShow, sources: list[str]) -> bool:
    """Whether a gig goes out: the person's choice for it, else for its source; never one
    that came from another server."""
    if show.source not in MAY_SHARE:
        return False
    return show.shared if show.shared is not None else show.source in sources


async def share(db: AsyncSession, user_id: int, show_ids: list[int], shared: bool | None) -> None:
    """A person's choice for one gig (all its sources' rows that may be shared): share it,
    don't, or (None) go by the choice for its source."""
    rows = list(
        await db.scalars(
            select(LiveShow).where(LiveShow.user_id == user_id, LiveShow.id.in_(show_ids))
        )
    )
    if not rows:
        raise NotTheirs
    allowed = [row for row in rows if row.source in MAY_SHARE]
    if shared and not allowed:
        raise MayNotShare(
            BY_NAME[rows[0].source].why
            if rows[0].source in BY_NAME
            else "Gigs from plugins stay on this server: they aren't passed on."
        )
    for row in allowed:
        row.shared = shared


# --- a person's own gigs ------------------------------------------------------------------------


@dataclass
class OwnGig:
    """A gig as a person describes it. The first act is the headliner."""

    acts: list[tuple[str, str | None]]  # (name, MusicBrainz ID when known)
    start_date: dt.date
    start_time: str | None = None
    end_date: dt.date | None = None
    name: str | None = None
    festival: bool = False
    venue: str | None = None
    city: str | None = None
    country: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    url: str | None = None


async def _values(db: AsyncSession, user_id: int, gig: OwnGig) -> dict[str, Any]:
    match = Matcher(await listened_artists(db, user_id), fuzzy=False)
    mine: dict[tuple[int, int], dict[str, Any]] = {}
    performers = []
    for position, (name, mbid) in enumerate(gig.acts):
        found = match(name, mbid)
        known = mbid or (found.mbid if found else None)
        performers.append(
            {"name": name, "headliner": position == 0} | ({"mbid": known} if known else {})
        )
        for library_id, item_key in found.refs if found else []:
            mine[(library_id, item_key)] = {
                "name": found.name if found else name,
                "headliner": position == 0,
                "library_id": library_id,
                "item_key": item_key,
            }
    live = await db.get(LiveSettings, user_id)
    distance = None
    if (
        live is not None
        and live.latitude is not None
        and live.longitude is not None
        and gig.latitude is not None
        and gig.longitude is not None
    ):
        distance = round(distance_km(live.latitude, live.longitude, gig.latitude, gig.longitude), 1)
    return {
        "name": gig.name or ", ".join(name for name, _ in gig.acts),
        "festival": gig.festival,
        "start_date": gig.start_date,
        "start_time": gig.start_time,
        "end_date": gig.end_date,
        "status": "scheduled",
        "venue": gig.venue,
        "city": gig.city,
        "region": None,
        "country": gig.country.upper() if gig.country else None,
        "latitude": gig.latitude,
        "longitude": gig.longitude,
        "distance_km": distance,
        "ticket_url": None,
        "seller": None,
        "page_url": web_link(gig.url),
        "performers": performers,
        "artists": list(mine.values()),
    }


async def add(db: AsyncSession, user_id: int, gig: OwnGig, now: dt.datetime) -> LiveShow:
    """Add a gig of a person's own. The caller commits."""
    show = LiveShow(
        user_id=user_id,
        source=OWN,
        source_id=uuid.uuid4().hex,
        fetched_at=now,
        **await _values(db, user_id, gig),
    )
    db.add(show)
    await db.flush()
    return show


async def _own(db: AsyncSession, user_id: int, show_id: int) -> LiveShow:
    show = await db.get(LiveShow, show_id)
    if show is None or show.user_id != user_id or show.source != OWN:
        raise NotTheirs
    return show


async def change(
    db: AsyncSession, user_id: int, show_id: int, gig: OwnGig, now: dt.datetime
) -> LiveShow:
    show = await _own(db, user_id, show_id)
    for name, value in (await _values(db, user_id, gig)).items():
        setattr(show, name, value)
    show.fetched_at = now
    return show


async def remove(db: AsyncSession, user_id: int, show_id: int) -> None:
    await db.delete(await _own(db, user_id, show_id))


async def counts(db: AsyncSession, user_id: int, today: dt.date) -> dict[str, int]:
    """How many upcoming gigs a person has from each source."""
    found = await db.execute(
        select(LiveShow.source, func.count())
        .where(
            LiveShow.user_id == user_id,
            func.coalesce(LiveShow.end_date, LiveShow.start_date) >= today,
        )
        .group_by(LiveShow.source)
    )
    return {source: count for source, count in found.all()}
