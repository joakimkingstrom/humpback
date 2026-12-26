"""Playlists for gigs, for people who turn them on (their profile):

- **Before** a gig they've starred, in the 30 days before it: the songs the artists have
  been playing lately: their last ten setlists on setlist.fm, the songs played at a quarter
  of those shows or more, in the order they usually come. Support acts first, as on the
  night. Refreshed weekly until the gig.
- **After** a gig they went to, in the two weeks after it: what was played, from the gig's
  setlists (looked up on setlist.fm, by artist and date, when the gig has none yet; they're
  kept on the gig, which also counts the songs as seen live).

Songs are matched to the library by title (a cover, if the artist's own version isn't
there, as the original artist's), and saved as a smart playlist of those songs in that
order, which the worker builds. A playlist that's deleted isn't made again.

People can also have them deleted some days, weeks or months after the
gig, by a daily job; they aren't made again either.
"""

from __future__ import annotations

import calendar
import datetime as dt
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import shared
from humpback.config import Settings
from humpback.db.instance import get_setlistfm_api_key
from humpback.db.models import Artist, Gig, GigPlaylist, LibraryConnection, LiveShow, Playlist, User
from humpback.gigs.imports import ImportError_, setlistfm_search
from humpback.library.queries import LONG_ENOUGH
from humpback.live.merge import merge
from humpback.playlists.definition import Definition
from humpback.playlists.images import PlaylistArt
from humpback.playlists.service import PlaylistError, remove_from_library
from humpback.sync.parse import normalise_artist, normalise_title

log = logging.getLogger(__name__)

BEFORE_DAYS = 30  # starred gigs this close get a playlist
REFRESH_EVERY = dt.timedelta(days=7)
AFTER_DAYS = 14  # gigs this recent get one, once their setlist is on setlist.fm
RECENT_SETLISTS = 10
MIN_SHARE = 0.25  # of those shows, to count as "been playing"
MIN_SONGS = 8  # fewer than this: the most played ones instead
FALLBACK_SONGS = 15
MAX_ARTISTS = 4  # per gig (a festival's bill can be long)


def bill_names(names: list[str]) -> str:
    """Names joined as "A", "A and B", or "A, B, and C" (an Oxford comma before the last of
    three or more)."""
    if len(names) <= 2:
        return " and ".join(names)
    return f"{', '.join(names[:-1])}, and {names[-1]}"


MAX_MISSING = 50  # setlist songs not in the library, listed on the playlist's card
SETLISTFM_INTERVAL = 0.6  # its limit is about two requests a second


def setlist_links(setlists: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """Each setlist's artist and its page on setlist.fm (only links to setlist.fm are kept:
    gigs imported from a file can carry any address)."""
    out: list[dict[str, str]] = []
    for s in setlists or []:
        url = s.get("url")
        if not (s.get("songs") and isinstance(url, str)):
            continue
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme == "https" and (host == "setlist.fm" or host.endswith(".setlist.fm")):
            out.append({"artist": str(s.get("artist") or ""), "url": url})
    return out


@dataclass
class SetSong:
    name: str
    cover: str | None = None  # the original artist, when it's a cover


@dataclass
class Part:
    """One artist's songs for the playlist, in order."""

    artist: str
    songs: list[SetSong]
    item_key: int | None = None  # the library artist, if known


@dataclass
class Made:
    """What a run did, and the playlists the worker should build."""

    made: int = 0
    refreshed: int = 0
    to_build: list[int] = field(default_factory=list)


def wants(user: User) -> tuple[bool, bool]:
    """(before, after): which gig playlists the user has turned on."""
    chosen = (user.preferences or {}).get("gig_playlists") or {}
    return chosen.get("before") is True, chosen.get("after") is True


def delete_after(user: User) -> tuple[int, str]:
    """(how many, "days" | "weeks" | "months") after the gig the user's gig playlists are
    deleted; (0, ...): kept."""
    chosen = (user.preferences or {}).get("gig_playlists") or {}
    n, unit = chosen.get("delete_after"), chosen.get("delete_unit")
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        n = 0
    return n, unit if unit in ("days", "weeks", "months") else "weeks"


def deleted_on(gig_date: dt.date, n: int, unit: str) -> dt.date:
    """The day a gig's playlist is deleted, n units after the gig (a month on, from 31
    January, is the last day of February)."""
    if unit == "days":
        return gig_date + dt.timedelta(days=n)
    if unit == "weeks":
        return gig_date + dt.timedelta(weeks=n)
    months = gig_date.month - 1 + n
    year, month = gig_date.year + months // 12, months % 12 + 1
    return dt.date(year, month, min(gig_date.day, calendar.monthrange(year, month)[1]))


def _due(user: User, gig_date: dt.date, today: dt.date) -> bool:
    """The user's playlist for this gig is old enough to be deleted."""
    n, unit = delete_after(user)
    return n > 0 and deleted_on(gig_date, n, unit) <= today


def nice_date(day: dt.date) -> str:
    return f"{day.day} {day:%b %Y}"


# --- setlist.fm -----------------------------------------------------------------------------


async def _search(http: httpx.AsyncClient, settings: Settings, key: str, **query: Any) -> list[Any]:
    """setlist.fm's setlist search, a request at a time at its pace."""
    await shared.gate("setlistfm", SETLISTFM_INTERVAL)
    found, _ = await setlistfm_search(http, settings.setlistfm_api_url, key, **query)
    return found


def _set_songs(songs: list[dict[str, Any]]) -> list[SetSong]:
    """A setlist's songs, without the ones played from tape (intros, outros)."""
    return [
        SetSong(str(s["name"]), s.get("cover"))
        for s in songs
        if isinstance(s, dict) and s.get("name") and not s.get("tape")
    ]


def usual_setlist(setlists: list[list[SetSong]]) -> list[SetSong]:
    """The songs of recent shows that come up at MIN_SHARE of them or more (else the most
    played), in the order they usually come."""
    if not setlists:
        return []
    count: dict[str, int] = defaultdict(int)
    where: dict[str, list[float]] = defaultdict(list)
    first: dict[str, SetSong] = {}
    for songs in setlists:
        seen: set[str] = set()
        for i, song in enumerate(songs):
            key = normalise_title(song.name)
            if key in seen:
                continue
            seen.add(key)
            count[key] += 1
            where[key].append(i / max(1, len(songs) - 1))
            first.setdefault(key, song)
    keys = [k for k in count if count[k] / len(setlists) >= MIN_SHARE]
    if len(keys) < MIN_SONGS:
        keys = sorted(count, key=lambda k: -count[k])[:FALLBACK_SONGS]
    keys.sort(key=lambda k: sum(where[k]) / len(where[k]))
    return [first[k] for k in keys]


async def recent_setlist(
    http: httpx.AsyncClient,
    settings: Settings,
    key: str,
    artist: str,
    mbid: str | None,
    today: dt.date,
) -> list[SetSong]:
    """What an artist has been playing lately (their last RECENT_SETLISTS shows)."""
    found = await _search(http, settings, key, artist=artist, mbid=mbid)
    setlists = [
        _set_songs(f.draft.setlists[0]["songs"])
        for f in found
        if f.draft.date < today and f.draft.setlists
    ][:RECENT_SETLISTS]
    return usual_setlist([s for s in setlists if s])


async def gig_setlists(
    http: httpx.AsyncClient,
    settings: Settings,
    key: str,
    gig: Gig,
    mbids: dict[str, str],
) -> list[dict[str, Any]]:
    """The gig's setlists on setlist.fm: each artist on the bill's, that day."""
    out = []
    for artist in gig.artists[:MAX_ARTISTS]:
        name = str(artist.get("name") or "")
        if not name:
            continue
        found = await _search(
            http, settings, key, artist=name, mbid=mbids.get(normalise_artist(name)), date=gig.date
        )
        for f in found:
            if f.draft.date == gig.date and f.draft.setlists:
                out.append(f.draft.setlists[0])
                break
    return out


# --- the library ----------------------------------------------------------------------------

# One release per song: the best-rated, else the earliest album (not a later live one).
_MATCH = text(
    f"""
    SELECT DISTINCT ON (t.title_norm) t.title_norm, t.item_key
    FROM tracks t
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
    LEFT JOIN artists ar ON ar.library_id = t.library_id AND ar.item_key = t.artist_item_key
    LEFT JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
    WHERE t.library_id = :library_id AND t.section_key = ANY(:sections)
      AND t.title_norm = ANY(:titles)
      AND (t.artist_key = :artist OR ar.name_key = :artist
           OR t.artist_item_key = CAST(:artist_item_key AS bigint))
    ORDER BY t.title_norm, CASE WHEN {LONG_ENOUGH} THEN s.user_rating END DESC NULLS LAST,
             al.year NULLS LAST, t.item_key
    """  # noqa: S608
)


async def _match(
    db: AsyncSession, conn: LibraryConnection, artist: str, item_key: int | None, titles: list[str]
) -> dict[str, int]:
    if not titles:
        return {}
    rows = await db.execute(
        _MATCH,
        {
            "user_id": conn.user_id,
            "library_id": conn.library_id,
            "sections": list(conn.music_section_keys),
            "titles": titles,
            "artist": normalise_artist(artist),
            "artist_item_key": item_key,
        },
    )
    return {title: key for title, key in rows.all()}


@dataclass
class Matched:
    """The setlists' songs found in a library (in order, each once), and those that weren't."""

    keys: list[int] = field(default_factory=list)
    missing: list[tuple[str, str]] = field(default_factory=list)  # (artist, song), each once
    wanted: int = 0  # different songs in the setlists


async def library_songs(db: AsyncSession, conn: LibraryConnection, parts: list[Part]) -> Matched:
    """The parts' songs in this server's library, in order (each once), and the ones it
    doesn't have."""
    out: list[int] = []
    seen: set[tuple[str, str]] = set()
    missing: list[tuple[str, str]] = []
    for part in parts:
        titles = [normalise_title(s.name) for s in part.songs]
        own = await _match(db, conn, part.artist, part.item_key, titles)
        covers: dict[tuple[str, str], int] = {}
        by_original: dict[str, list[str]] = defaultdict(list)
        for song, title in zip(part.songs, titles, strict=True):
            if title not in own and song.cover:
                by_original[song.cover].append(title)
        for original, wanted in by_original.items():
            for title, key in (await _match(db, conn, original, None, wanted)).items():
                covers[(original, title)] = key
        for song, title in zip(part.songs, titles, strict=True):
            found = own.get(title) or (covers.get((song.cover, title)) if song.cover else None)
            song_key = (normalise_artist(part.artist), title)
            first = song_key not in seen
            seen.add(song_key)
            if found is None:
                if first:
                    missing.append((part.artist, song.name))
            elif found not in out:
                out.append(found)
    return Matched(out, missing, len(seen))


async def _best_library(
    db: AsyncSession, servers: list[LibraryConnection], parts: list[Part]
) -> tuple[LibraryConnection | None, Matched]:
    """The user's server whose library has the most of the songs."""
    best: tuple[LibraryConnection | None, Matched] = (None, Matched())
    for conn in servers:
        matched = await library_songs(db, conn, parts)
        if best[0] is None or len(matched.keys) > len(best[1].keys):
            best = (conn, matched)
    if not best[1].keys:  # none anywhere: still say how many songs there were
        best = (None, best[1])
    return best


# --- making them ----------------------------------------------------------------------------


async def _save(
    db: AsyncSession,
    *,
    record: GigPlaylist | None,
    user: User,
    kind: str,
    ref: str,
    gig_date: dt.date,
    conn: LibraryConnection | None,
    matched: Matched,
    name: str,
    description: str,
    now: dt.datetime,
    result: Made,
    headliner: int | None = None,
    links: list[dict[str, str]] | None = None,
) -> None:
    """Make or update the playlist (when songs matched), and remember it, with the setlist
    songs the library doesn't have (shown on its card). A new one gets the gig playlists'
    image (the server's preset for them, with the headliner's photo when it's an artist
    photo)."""
    songs = matched.keys
    if record is None:
        record = GigPlaylist(user_id=user.id, kind=kind, ref=ref, made_at=now, songs=0)
        db.add(record)
    record.gig_date, record.songs, record.refreshed_at = gig_date, len(songs), now
    if not songs or conn is None:
        await db.flush()
        return
    playlist = await db.get(Playlist, record.playlist_id) if record.playlist_id else None
    if playlist is None:
        art = PlaylistArt(kind="preset", gigs=True, artist_key=headliner)
        playlist = Playlist(connection_id=conn.id, schedule="manual", art=art.model_dump())
        db.add(playlist)
        result.made += 1
    else:
        result.refreshed += 1
    playlist.name, playlist.description = name[:200], description
    playlist.definition = Definition(tracks=songs, order="listed", limit=None).model_dump()
    playlist.display = {
        "gig": {"kind": kind, "date": gig_date.isoformat()},
        "setlist": {
            "songs": matched.wanted,
            "missing": [
                {"artist": artist, "title": title}
                for artist, title in matched.missing[:MAX_MISSING]
            ],
            "missing_count": len(matched.missing),
            # The setlists on setlist.fm (the playlist of a gig that's been: one each).
            **({"links": links} if links else {}),
        },
    }
    playlist.status, playlist.error = "queued", None
    await db.flush()
    record.playlist_id = playlist.id
    result.to_build.append(playlist.id)


def _deleted(record: GigPlaylist | None) -> bool:
    """Made once and since deleted by the user: not made again."""
    return record is not None and record.playlist_id is None and record.songs > 0


async def _mbids(
    db: AsyncSession, servers: list[LibraryConnection], names: list[str]
) -> dict[str, str]:
    """MusicBrainz IDs of library artists by normalised name (to find their setlists)."""
    keys = [normalise_artist(n) for n in names]
    rows = await db.execute(
        select(Artist.name_key, Artist.mbid).where(
            Artist.library_id.in_([conn.library_id for conn in servers]),
            Artist.name_key.in_(keys),
            Artist.mbid.is_not(None),
        )
    )
    return {key: mbid for key, mbid in rows.all() if key and mbid}


async def make_gig_playlists(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    user: User,
    now: dt.datetime | None = None,
) -> Made:
    """Make (or refresh) the user's gig playlists that are due. Commits as it goes."""
    result = Made()
    before, after = wants(user)
    if not (before or after):
        return result
    key, _ = await get_setlistfm_api_key(db, settings)
    if not key:
        return result
    servers = [
        conn
        for conn in await db.scalars(
            select(LibraryConnection).where(LibraryConnection.user_id == user.id)
        )
        if conn.music_section_keys
    ]
    if not servers:
        return result
    now = now or dt.datetime.now(dt.UTC)
    today = now.date()
    try:
        if before:
            await _before(db, http, settings, key, user, servers, today, now, result)
        if after:
            await _after(db, http, settings, key, user, servers, today, now, result)
    except ImportError_ as exc:  # setlist.fm unreachable or busy: next run
        log.info("gig playlists for user %s paused: %s", user.id, exc)
    await db.commit()
    return result


async def _before(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    key: str,
    user: User,
    servers: list[LibraryConnection],
    today: dt.date,
    now: dt.datetime,
    result: Made,
) -> None:
    rows = list(
        await db.scalars(
            select(LiveShow)
            .where(
                LiveShow.user_id == user.id,
                LiveShow.starred_at.is_not(None),
                LiveShow.start_date >= today,
                LiveShow.start_date <= today + dt.timedelta(days=BEFORE_DAYS),
            )
            .order_by(LiveShow.start_date, LiveShow.id)
        )
    )
    known = {
        r.ref: r
        for r in await db.scalars(
            select(GigPlaylist).where(GigPlaylist.user_id == user.id, GigPlaylist.kind == "before")
        )
    }
    for group in merge(rows):
        refs = show_refs(group)
        record = next((known[r] for r in refs if r in known), None)
        if _deleted(record) or (record and now - record.refreshed_at < REFRESH_EVERY):
            continue
        await _make_before(
            db, http, settings, key, user, servers, group, record, today, now, result
        )
        await db.commit()


def show_refs(group: list[LiveShow]) -> list[str]:
    return [f"{r.source}:{r.source_id}"[:128] for r in sorted(group, key=lambda r: r.id)]


async def _make_before(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    key: str,
    user: User,
    servers: list[LibraryConnection],
    group: list[LiveShow],
    record: GigPlaylist | None,
    today: dt.date,
    now: dt.datetime,
    result: Made,
) -> bool:
    """Make or refresh one gig's playlist (its rows from every source). False: none of the
    user's artists are on the bill."""
    refs = show_refs(group)
    # The user's artists on the bill (headliners last: they play last).
    artists: dict[str, dict[str, Any]] = {}
    for row in group:
        for a in row.artists:
            artists.setdefault(normalise_artist(a["name"]), a)
    bill = sorted(artists.values(), key=lambda a: bool(a.get("headliner")))[-MAX_ARTISTS:]
    if not bill:
        return False
    mbids = await _mbids(db, servers, [a["name"] for a in bill])
    parts = []
    for a in bill:
        usual = await recent_setlist(
            http, settings, key, a["name"], mbids.get(normalise_artist(a["name"])), today
        )
        parts.append(Part(a["name"], usual, a.get("item_key")))
    conn, matched = await _best_library(db, servers, parts)
    show = group[0]
    names = bill_names(list(reversed([a["name"] for a in bill])))  # headliners first
    place = ", ".join(x for x in (show.venue, show.city) if x)
    await _save(
        db,
        record=record,
        user=user,
        kind="before",
        ref=record.ref if record else refs[0],
        gig_date=show.start_date,
        conn=conn,
        matched=matched,
        headliner=bill[-1].get("item_key") if bill else None,  # headliners last
        name=f"{names} pre-gig playlist",
        description=(
            f"What {names} {'has' if len(bill) == 1 else 'have'} been playing lately "
            f"(recent setlists on setlist.fm), for the gig"
            + (f" at {place}" if place else "")
            + f" on {nice_date(show.start_date)}. Made by Humpback, refreshed weekly "
            "until the gig."
        ),
        now=now,
        result=result,
    )
    return True


class ShowPlaylistError(Exception):
    """A gig's playlist can't be made (said why)."""


async def make_show_playlist(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    user: User,
    show_id: int,
    now: dt.datetime | None = None,
) -> tuple[Made, int | None]:
    """Make (or rebuild) the playlist for one upcoming gig now, asked for from its row:
    also when it was deleted before, and whether or not gig playlists are turned on.
    Returns what was done and the playlist (None: no songs found). Commits."""
    key, _ = await get_setlistfm_api_key(db, settings)
    if not key:
        raise ShowPlaylistError("setlist.fm isn't set up: an admin can add its API key.")
    servers = [
        conn
        for conn in await db.scalars(
            select(LibraryConnection).where(LibraryConnection.user_id == user.id)
        )
        if conn.music_section_keys
    ]
    if not servers:
        raise ShowPlaylistError("Set up a music folder first.")
    show = await db.get(LiveShow, show_id)
    if show is None or show.user_id != user.id:
        raise LookupError(show_id)
    now = now or dt.datetime.now(dt.UTC)
    same_day = list(
        await db.scalars(
            select(LiveShow).where(
                LiveShow.user_id == user.id, LiveShow.start_date == show.start_date
            )
        )
    )
    group = next((g for g in merge(same_day) if any(r.id == show.id for r in g)), [show])
    refs = show_refs(group)
    record = await db.scalar(
        select(GigPlaylist).where(
            GigPlaylist.user_id == user.id, GigPlaylist.kind == "before", GigPlaylist.ref.in_(refs)
        )
    )
    result = Made()
    try:
        made = await _make_before(
            db, http, settings, key, user, servers, group, record, now.date(), now, result
        )
    except ImportError_ as exc:
        raise ShowPlaylistError("setlist.fm didn't answer; try again in a while.") from exc
    if not made:
        raise ShowPlaylistError("None of the artists on the bill are in your library.")
    await db.commit()
    record = await db.scalar(
        select(GigPlaylist).where(
            GigPlaylist.user_id == user.id, GigPlaylist.kind == "before", GigPlaylist.ref.in_(refs)
        )
    )
    return result, record.playlist_id if record else None


async def _after(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    key: str,
    user: User,
    servers: list[LibraryConnection],
    today: dt.date,
    now: dt.datetime,
    result: Made,
) -> None:
    gigs = list(
        await db.scalars(
            select(Gig)
            .where(
                Gig.user_id == user.id,
                Gig.date < today,
                Gig.date >= today - dt.timedelta(days=AFTER_DAYS),
            )
            .order_by(Gig.date, Gig.id)
        )
    )
    done = set(
        await db.scalars(
            select(GigPlaylist.ref).where(
                GigPlaylist.user_id == user.id, GigPlaylist.kind == "after"
            )
        )
    )
    for gig in gigs:
        if str(gig.id) in done:
            await _add_links(db, user, gig)  # made before the links were kept
            continue
        if not gig.artists or _due(user, gig.date, today):
            continue
        if not gig.setlists:
            mbids = await _mbids(db, servers, [str(a.get("name") or "") for a in gig.artists])
            found = await gig_setlists(http, settings, key, gig, mbids)
            if not found:
                continue  # not on setlist.fm yet: next run
            gig.setlists = found
            await db.commit()
        # In the order played: the bill lists headliners first, they play last.
        order = [normalise_artist(str(a.get("name") or "")) for a in gig.artists]
        setlists = sorted(
            gig.setlists,
            key=lambda s: (
                -order.index(normalise_artist(s["artist"]))
                if normalise_artist(s["artist"]) in order
                else 0
            ),
        )
        parts = [
            Part(str(s["artist"]), _set_songs(s.get("songs") or []), _item_key(gig, s["artist"]))
            for s in setlists
        ]
        conn, matched = await _best_library(db, servers, parts)
        names = bill_names([str(a.get("name")) for a in gig.artists[:MAX_ARTISTS]])
        place = ", ".join(x for x in (gig.venue, gig.city) if x)
        await _save(
            db,
            record=None,
            user=user,
            kind="after",
            ref=str(gig.id),
            gig_date=gig.date,
            conn=conn,
            matched=matched,
            headliner=_item_key(gig, str(gig.artists[0].get("name") or "")),
            name=f"{names} post-gig playlist",
            description=(
                "What was played"
                + (f" at {place}" if place else "")
                + f" on {nice_date(gig.date)}, from setlist.fm. Made by Humpback."
            ),
            now=now,
            result=result,
            links=setlist_links(setlists),
        )
        await db.commit()


async def _add_links(db: AsyncSession, user: User, gig: Gig) -> None:
    """Give a post-gig playlist made before the setlists' links were kept its links (only the
    playlist's card changes, not its songs)."""
    links = setlist_links(gig.setlists)
    if not links:
        return
    record = await db.scalar(
        select(GigPlaylist).where(
            GigPlaylist.user_id == user.id,
            GigPlaylist.kind == "after",
            GigPlaylist.ref == str(gig.id),
            GigPlaylist.playlist_id.is_not(None),
        )
    )
    playlist = await db.get(Playlist, record.playlist_id) if record and record.playlist_id else None
    display = playlist.display if playlist else None
    setlist = display.get("setlist") if isinstance(display, dict) else None
    if not playlist or not isinstance(display, dict) or not isinstance(setlist, dict):
        return
    if "links" in setlist:
        return
    playlist.display = {**display, "setlist": {**setlist, "links": links}}
    await db.commit()


def _item_key(gig: Gig, artist: str) -> int | None:
    wanted = normalise_artist(artist)
    for a in gig.artists:
        if normalise_artist(str(a.get("name") or "")) == wanted and a.get("item_key"):
            return int(a["item_key"])
    return None


# --- deleting old ones ----------------------------------------------------------------------


async def delete_old_gig_playlists(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    user: User,
    now: dt.datetime | None = None,
) -> int:
    """Delete the user's gig playlists that are old enough (their setting).
    Their records stay, so they aren't made again. One that can't be deleted now is left
    for the next run. Returns how many went. Commits as it goes."""
    if delete_after(user)[0] == 0:
        return 0
    today = (now or dt.datetime.now(dt.UTC)).date()
    records = list(
        await db.scalars(
            select(GigPlaylist).where(
                GigPlaylist.user_id == user.id,
                GigPlaylist.playlist_id.is_not(None),
                GigPlaylist.gig_date < today,
            )
        )
    )
    deleted = 0
    for record in records:
        if not _due(user, record.gig_date, today):
            continue
        playlist = await db.get(Playlist, record.playlist_id)
        if playlist is not None:
            try:
                await remove_from_library(db, http, settings, playlist)
            except PlaylistError as exc:
                log.info("old gig playlist %s not deleted yet: %s", playlist.id, exc)
                continue
            await db.delete(playlist)
            deleted += 1
        record.playlist_id = None
        record.songs = max(record.songs, 1)  # counts as deleted: not made again
        await db.commit()
    return deleted
