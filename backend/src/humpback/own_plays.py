"""Plays of a library of Humpback's own, counted here.

The player says what it's doing every quarter of a minute (the timeline).
It's counted as it's told: a track is played once it's half heard, or four minutes of it
(the rule scrobbling goes by), and is a listen from when it started, in the same history as
every other play (source "own"), so the stats, the achievements and scrobbling to other
services follow. A track left before that, having started, is a skip. Each track is also
noted as it plays (`play_sessions`: how far it got, on what, from where), which is what the
skip statistics go by.

What's playing is noted on the queue (`own_queues.playing`), so a play is counted once however
often the player reports, and a track played again from the start is a play of its own.
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_queues
from humpback.config import Settings
from humpback.db.models import Album, Artist, Listen, PlaySession, Track, UserItemState
from humpback.db.models.base import utcnow
from humpback.sync.parse import normalise_artist, normalise_title

SOURCE = "own"
COUNTS_AFTER_MS = 4 * 60 * 1000  # ...or half the track, whichever comes first
MIN_LENGTH_MS = 30 * 1000  # shorter than this is never a play
SKIP_AFTER_MS = 2 * 1000  # left before it's a play, but after this much: a skip
AGAIN_MS = 30 * 1000  # this far back from where it was: played again from the start


@dataclass(frozen=True)
class Where:
    """Where a play was heard: the player ("Firefox · macOS", or an app's name) and the
    address it asked from."""

    client: str | None = None
    address: str | None = None


_BROWSERS = (
    ("HumpbackDesktop/", "Humpback"),
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("FxiOS/", "Firefox"),
    ("CriOS/", "Chrome"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
_SYSTEMS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("CrOS", "ChromeOS"),
    ("Mac OS X", "macOS"),
    ("Macintosh", "macOS"),
    ("Windows", "Windows"),
    ("Linux", "Linux"),
)


_IOS_APP = re.compile(r"HumpbackiOS/([0-9][0-9A-Za-z.]{0,19})")


def player_of(user_agent: str | None, device: str | None = None) -> str | None:
    """ "Firefox · macOS": the browser and the system, as far as the browser's own
    description says. "Humpback on Studio Mac": one of Humpback's apps that says which
    device it's on (the X-Humpback-Device header, the device's name URL-encoded); "Humpback
    iOS v. 0.1" for an iPhone app that doesn't. None when it says none of these."""
    if named := device_name(device):
        return f"Humpback on {named}"
    said = user_agent or ""
    if app := _IOS_APP.search(said):
        return f"Humpback iOS v. {app.group(1)}"
    parts = [
        next((name for mark, name in _BROWSERS if mark in said), None),
        next((name for mark, name in _SYSTEMS if mark in said), None),
    ]
    return " · ".join(p for p in parts if p) or None


def kind_of(user_agent: str | None) -> str:
    """What kind of player it is, for its icon: "phone" (the iPhone app), "desktop" (the
    desktop app) or "browser"."""
    said = user_agent or ""
    if _IOS_APP.search(said):
        return "phone"
    if "HumpbackDesktop/" in said:
        return "desktop"
    return "browser"


def device_name(said: str | None) -> str | None:
    """A device's name as an app sends it (URL-encoded), kept short and plain: no control
    characters, spaces as one."""
    plain = " ".join(unquote(said or "").split())
    plain = "".join(c for c in plain if c.isprintable())[:60].strip()
    return plain or None


def app_name(name: str | None) -> str | None:
    """An app's own name for itself (the Subsonic API's `c`), kept short and plain."""
    plain = re.sub(r"[^\w .+-]", "", name or "").strip()[:60]
    return plain or None


async def placed(
    db: AsyncSession, settings: Settings, library_id: int, where: Where | None
) -> dict[str, Any]:
    """What a listen says about where it was heard, as a Plex play does: the player, the
    address, home network or not, and the place (the server's own for home-network plays)."""
    if where is None:
        return {}
    out: dict[str, Any] = {"client": where.client[:200] if where.client else None}
    try:
        ip = ipaddress.ip_address(where.address or "")
    except ValueError:
        return out
    from humpback.history.geo import geo_lookup
    from humpback.history.places import Placer

    geo = geo_lookup(settings)
    network = "wan" if ip.is_global else "lan"
    place = await Placer(db, geo).place(library_id, str(ip), network)
    return {
        **out,
        "address": str(ip)[:64],
        "network": network,
        "location": "Local network" if network == "lan" else geo.lookup(str(ip)),
        "country_code": place.country_code if place else None,
        "continent_code": place.continent_code if place else None,
    }


async def _states(
    db: AsyncSession, library_id: int, user_id: int, keys: list[int | None], **values: Any
) -> None:
    await db.execute(
        update(UserItemState)
        .where(
            UserItemState.user_id == user_id,
            UserItemState.library_id == library_id,
            UserItemState.item_key.in_([k for k in keys if k is not None]),
        )
        .values(**values)
    )


async def _listen(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    key: int,
    started: dt.datetime,
    ref: str,
    heard_at: dict[str, Any] | None = None,
    *,
    late: bool = False,
) -> bool:
    """The play in the history, and on the track, its album and its artist. `late`: told
    afterwards, so they were last played then, not now (unless they've been played since)."""
    row = (
        await db.execute(
            select(Track, Album, Artist)
            .outerjoin(
                Album,
                and_(Album.library_id == library_id, Album.item_key == Track.album_item_key),
            )
            .outerjoin(
                Artist,
                and_(Artist.library_id == library_id, Artist.item_key == Track.artist_item_key),
            )
            .where(Track.library_id == library_id, Track.item_key == key)
        )
    ).first()
    if row is None:
        return False
    track, album, artist = row
    name = track.original_title or (artist.title if artist else None)
    if not name or not track.title:
        return False
    added = await db.execute(
        insert(Listen)
        .values(
            user_id=user_id,
            listened_at=started,
            source=SOURCE,
            artist_name=name,
            album_name=album.title if album else None,
            track_name=track.title,
            artist_key=normalise_artist(name),
            album_key=normalise_title(album.title) if album else None,
            track_key=normalise_title(track.title),
            duration_ms=track.duration_ms,
            artist_mbid=artist.mbid if artist and not track.original_title else None,
            release_mbid=album.mbid if album else None,
            recording_mbid=track.mbid,
            library_id=library_id,
            item_key=key,
            source_ref=ref,
            **(heard_at or {}),
        )
        .on_conflict_do_nothing()
        .returning(Listen.id)
    )
    if added.first() is None:
        return False
    await _states(
        db,
        library_id,
        user_id,
        [key, track.album_item_key, track.artist_item_key],
        view_count=UserItemState.view_count + 1,
        # (GREATEST passes over a null: never played before.)
        last_viewed_at=func.greatest(UserItemState.last_viewed_at, started) if late else utcnow(),
    )
    return True


async def heard(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    key: int,
    started: dt.datetime,
    ref: str,
    heard_at: dict[str, Any] | None = None,
) -> bool:
    """A play told whole, by an app that keeps count itself (the Subsonic API's scrobble):
    in the history and on the track, as one the player here reported is. `heard_at`: where
    (`placed`)."""
    return await _listen(db, library_id, user_id, key, started, ref, heard_at, late=True)


async def counted_already(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    key: int,
    started: dt.datetime,
    duration_ms: int | None,
) -> bool:
    """Whether a play of the track that started about then is in the history: the same one,
    told twice (the answer to the first was lost, say). A track counts once it's half heard,
    so another play of it can't have started sooner than that after this one."""
    apart = min(COUNTS_AFTER_MS, max(MIN_LENGTH_MS, duration_ms or 0) // 2)
    near = dt.timedelta(milliseconds=apart)
    found = await db.scalar(
        select(Listen.id)
        .where(
            Listen.user_id == user_id,
            Listen.library_id == library_id,
            Listen.item_key == key,
            Listen.source == SOURCE,
            Listen.listened_at > started - near,
            Listen.listened_at < started + near,
        )
        .limit(1)
    )
    return found is not None


_PLACE = ("client", "address", "network", "location", "country_code", "continent_code")


async def _seen(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    session_key: str,
    key: int,
    started: dt.datetime,
    before: dict[str, Any],
    heard_at: dict[str, Any] | None,
) -> int | None:
    """A track starting, noted as it plays (`play_sessions`): how far it gets is what tells a
    skip from a play in the statistics. What played `before` on this queue ended as this one
    started. Returns the row's id."""
    if before.get("seen"):
        await db.execute(
            update(PlaySession)
            .where(PlaySession.id == before["seen"], PlaySession.ended_at.is_(None))
            .values(ended_at=func.greatest(PlaySession.last_seen_at, started))
        )
    where = {name: (heard_at or {}).get(name) for name in _PLACE}
    seen: int | None = await db.scalar(
        insert(PlaySession)
        .values(
            library_id=library_id,
            user_id=user_id,
            session_key=session_key[:64],
            item_key=key,
            started_at=started,
            last_seen_at=started,
            **where,
        )
        .on_conflict_do_nothing()
        .returning(PlaySession.id)
    )
    return seen


async def told(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    queue_id: int,
    item_id: int,
    *,
    time_ms: int,
    duration_ms: int,
    heard_at: dict[str, Any] | None = None,
) -> dt.datetime | None:
    """What the player says it's playing, and where in it. Returns when the play started,
    the moment it becomes one (the caller commits, then has the history follow up).
    `heard_at`: where it's playing (`placed`), kept with the play."""
    queue = await own_queues.queue_row(db, library_id, user_id, queue_id, change=True)
    key = next((int(k) for i, k in queue.items if int(i) == item_id), None)
    if key is None:
        return None
    now = utcnow()
    playing: dict[str, Any] = dict(queue.playing or {})
    other = playing.get("item") != item_id
    if other or time_ms + AGAIN_MS < int(playing.get("at_ms") or 0):
        left = int(playing.get("at_ms") or 0)
        if other and playing and not playing.get("counted") and left >= SKIP_AFTER_MS:
            await _states(
                db,
                library_id,
                user_id,
                [playing.get("track")],
                skip_count=UserItemState.skip_count + 1,
            )
        started = now - dt.timedelta(milliseconds=time_ms)
        seen = await _seen(
            db, library_id, user_id, f"own:{queue_id}:{item_id}", key, started, playing, heard_at
        )
        playing = {
            "item": item_id,
            "track": key,
            "started": started.isoformat(),
            "counted": False,
            "seen": seen,
        }
    playing["at_ms"] = time_ms
    if playing.get("seen"):
        await db.execute(
            update(PlaySession)
            .where(PlaySession.id == playing["seen"])
            .values(
                last_seen_at=now,
                max_offset_ms=func.greatest(PlaySession.max_offset_ms, time_ms),
                duration_ms=duration_ms or PlaySession.duration_ms,
            )
        )
    counted = None
    if (
        not playing["counted"]
        and duration_ms >= MIN_LENGTH_MS
        and time_ms >= min(duration_ms // 2, COUNTS_AFTER_MS)
    ):
        playing["counted"] = True
        started = dt.datetime.fromisoformat(playing["started"])
        ref = f"own:{queue_id}:{item_id}:{int(started.timestamp())}"
        if await _listen(db, library_id, user_id, key, started, ref, heard_at):
            counted = started
    queue.playing = playing
    if queue.selected_item_id != item_id:
        queue.selected_item_id = item_id
    queue.used_at = now
    return counted
