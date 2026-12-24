"""Asking the plugins that are on, for each kind, where that kind's built-in sources are asked:
gigs in humpback.live.refresh, album ratings in humpback.album_ratings, lyrics in
humpback.tags.lyrics (after LRCLIB), texts in humpback.about, and pictures in
humpback.plugins.pictures (a tab of their own where pictures are chosen)."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
from collections.abc import Callable, Iterable
from typing import Any

from humpback.artwork.sources import Candidate
from humpback.live.events import Event, Performer
from humpback.plugins import asking, kinds
from humpback.plugins.store import Active

log = logging.getLogger(__name__)

MOST_GIGS = 1000  # kept from one plugin, in one look


def _when(value: Any) -> tuple[dt.date, str | None] | tuple[None, None]:
    return value if isinstance(value, tuple) else (None, None)


def gig(plugin: Active, values: dict[str, Any], artist: str | None = None) -> Event | None:
    """A plugin's result as a gig. `artist`: who it was asked for (they're on, whatever the
    result says)."""
    day, time = _when(values.get("starts"))
    if day is None:
        return None
    end, _ = _when(values.get("ends"))
    performers = [
        Performer(name, headliner=i == 0) for i, name in enumerate(values.get("performers") or [])
    ]
    if artist and not any(p.name.casefold() == artist.casefold() for p in performers):
        performers.insert(0, Performer(artist, headliner=True))
    # (No id from the source: one from what makes it this gig.)
    what = "|".join(str(values.get(k) or "") for k in ("title", "venue", "city"))
    ident = hashlib.sha1(f"{day}|{what}".encode(), usedforsecurity=False).hexdigest()[:32]
    return Event(
        id=ident,
        name=str(values["title"]),
        festival=False,
        start_date=day,
        start_time=time,
        end_date=end,
        status="cancelled" if values.get("cancelled") else "scheduled",
        venue=values.get("venue"),
        city=values.get("city"),
        region=values.get("region"),
        country=values.get("country"),
        latitude=values.get("latitude"),
        longitude=values.get("longitude"),
        ticket_url=values.get("tickets"),
        seller=None,
        page_url=values.get("link"),
        performers=performers,
    )


def place_values(
    latitude: float, longitude: float, radius_km: int, start: dt.date, end: dt.date
) -> dict[str, str]:
    return {
        "place.latitude": f"{latitude:.4f}",
        "place.longitude": f"{longitude:.4f}",
        "place.radius_km": str(radius_km),
        "date.from": start.isoformat(),
        "date.to": end.isoformat(),
    }


async def gigs(
    plugin: Active,
    asked: Iterable[tuple[dict[str, str], str | None]],
    reserve: Callable[[], Any],
) -> list[Event]:
    """The gigs a plugin finds: one request for each of `asked` (its values, and the artist
    it's for when it's asked by artist), each first allowed by `reserve` (False: the day's
    requests are used up). Raises asking.AskError."""
    found: list[Event] = []
    for values, artist in asked:
        if not await reserve():
            raise asking.AskError(f"Today's requests to {plugin.manifest.name} are used up.")
        answer = await asking.ask(plugin.manifest, values, plugin.key)
        if answer is None:
            continue
        for result in kinds.results(plugin.manifest, answer):
            if (event := gig(plugin, result, artist)) is not None:
                found.append(event)
        if len(found) >= MOST_GIGS:
            break
    return found[:MOST_GIGS]


async def album_rating(plugin: Active, values: dict[str, str]) -> dict[str, Any] | None:
    """A plugin's rating for an album (on Humpback's scale, 0 to 10), or None when it has
    none. Raises asking.AskError."""
    answer = await asking.ask(plugin.manifest, values, plugin.key)
    if answer is None:
        return None
    for result in kinds.results(plugin.manifest, answer):
        rating = kinds.rating_out_of_ten(plugin.manifest, result)
        if rating is None:
            continue
        votes = result.get("votes")
        return {
            "rating": rating,
            "votes": int(votes) if isinstance(votes, float) and votes >= 0 else None,
            "url": result.get("link"),
        }
    return None


async def lyrics(plugin: Active, values: dict[str, str]) -> dict[str, Any] | None:
    """A plugin's lyrics for a track (synced, plain, or none: instrumental), or None when it
    has none. Raises asking.AskError."""
    answer = await asking.ask(plugin.manifest, values, plugin.key)
    if answer is None:
        return None
    for result in kinds.results(plugin.manifest, answer):
        synced, plain = result.get("synced"), result.get("plain")
        if synced or plain or result.get("instrumental"):
            return {"synced": synced, "plain": plain, "instrumental": not (synced or plain)}
    return None


async def text(plugin: Active, values: dict[str, str]) -> dict[str, Any] | None:
    """What a plugin has written about an artist or an album, or None when it has nothing.
    Raises asking.AskError."""
    answer = await asking.ask(plugin.manifest, values, plugin.key)
    if answer is None:
        return None
    for result in kinds.results(plugin.manifest, answer):
        return {
            "text": result["text"],
            "url": result.get("link"),
            "language": str(result.get("language") or "en")[:12],
            "licence": str(result["licence"])[:40] if result.get("licence") else None,
        }
    return None


MOST_PICTURES = 60  # offered from one answer


def _side(value: Any) -> int | None:
    return int(value) if isinstance(value, float) and 0 < value < 100_000 else None


async def pictures(plugin: Active, values: dict[str, str]) -> list[Candidate]:
    """A plugin's pictures for an artist or an album, each once, in its order (only those on
    its hosts). Raises asking.AskError."""
    answer = await asking.ask(plugin.manifest, values, plugin.key)
    if answer is None:
        return []
    out: dict[str, Candidate] = {}
    for result in kinds.results(plugin.manifest, answer):
        url = str(result["url"])
        if url in out:
            continue
        out[url] = Candidate(
            url=url,
            thumb_url=result.get("thumb"),
            label=result.get("label"),
            width=_side(result.get("width")),
            height=_side(result.get("height")),
        )
        if len(out) >= MOST_PICTURES:
            break
    return list(out.values())
