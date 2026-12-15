"""Taking in what one person had in a Plekstender instance (Humpback's predecessor, which
worked on a Plex server): the one-off step for someone moving from it to Humpback.

The file is made on Plekstender's side by `backend/scripts/plekstender-export.sql` (one JSON
document, for one person there) and taken in here for one person here
(`humpback import-plekstender FILE --user NAME`):

- **Ratings and play counts**, on the tracks, albums and artists of the library of
  Humpback's own. A track here is the one with the same file (the two libraries' paths
  differ only in where the music folder is), or failing that the one track with the same
  artist, album and title; albums and artists follow their tracks (as when a Plex library
  is brought over: humpback.own_import). A rating given here already stays; plays are the
  higher of the two.
- **The listening history**: every listen, as it was (a play already here isn't doubled).
- **Gigs**: the ones gone to, with their setlists, and the upcoming ones with their stars
  and tickets. Their artists are linked to the library's again, by name.

Nothing is taken away, so it can be run again.
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
from collections import Counter
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_import, own_library
from humpback.db.models import Gig, Library, LibraryConnection, Listen, LiveShow, User
from humpback.gigs.service import library_matcher
from humpback.history.duplicates import mark_duplicates
from humpback.history.listen_counts import refresh_listen_counts
from humpback.live.refresh import Matcher

FORMAT = "plekstender-export"
CHUNK = 5000
# How much of a file's path has to be the same for it to be the same file: the last
# folders and the file's name (artist/album/track, as music folders are laid out).
TAIL = 3


class NotAnExport(ValueError):
    """The file isn't one this can read (or names nobody there)."""


def read_export(raw: bytes) -> dict[str, Any]:
    """The export as it came (gzipped or not), read; NotAnExport, saying why, when it can't be
    (an empty file, most often: psql's output went somewhere else)."""
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    if not raw.strip():
        raise NotAnExport(
            "The export is empty. Check the file psql wrote: when psql runs inside "
            "Plekstender's database container, the file it writes is in that container."
        )
    try:
        data = json.loads(raw)
    except ValueError as exc:
        start = raw[:60].decode("utf-8", "replace")
        raise NotAnExport(f"This isn't a Plekstender export: it isn't JSON ({start!r}…)") from exc
    if not isinstance(data, dict):
        raise NotAnExport(
            "This isn't a Plekstender export (backend/scripts/plekstender-export.sql)"
        )
    return data


def _when(value: Any) -> dt.datetime | None:
    return dt.datetime.fromisoformat(value) if value else None


def _day(value: Any) -> dt.date | None:
    return dt.date.fromisoformat(value[:10]) if value else None


def _tail(path: str) -> str:
    return "/".join(path.replace("\\", "/").split("/")[-TAIL:])


def prefixes(theirs: list[Any], ours: list[Any]) -> tuple[str | None, str | None]:
    """Where the music folder was there, and where it is here: worked out from files whose
    last folders and names are the same on both sides (the pair most of them agree on)."""
    here: dict[str, str | None] = {}
    for row in ours:
        if row[1]:
            tail = _tail(row[1])
            here[tail] = None if tail in here else row[1]  # (said twice: can't be told)
    seen: Counter[tuple[str, str]] = Counter()
    for row in theirs:
        mine = here.get(_tail(row[1])) if row[1] else None
        if not mine:
            continue
        a, b = row[1].replace("\\", "/").split("/"), mine.split("/")
        same = 0
        while same < min(len(a), len(b)) and a[-1 - same] == b[-1 - same]:
            same += 1
        seen["/".join(a[: len(a) - same]), "/".join(b[: len(b) - same])] += 1
        if sum(seen.values()) >= 2000:
            break
    if not seen:
        return None, None
    (there, mine_), _ = seen.most_common(1)[0]
    return there or "/", mine_ or "/"


async def _states(db: AsyncSession, user: User, own: Library, data: dict[str, Any]) -> int:
    """Ratings and play counts onto the library's own items. How many items got something."""
    ours = await own_import._tracks(db, own.id)
    by_library: dict[int, list[Any]] = {}
    for row in data.get("tracks", []):
        by_library.setdefault(row[0], []).append(row[1:])
    # (ours key → rating, rated at, plays, skips, last played): the most of what maps to it.
    got: dict[int, list[Any]] = {}
    for library, theirs in by_library.items():
        there, here = prefixes(theirs, ours)
        places: Any = SimpleNamespace(library_path_prefix=there, local_path_prefix=here)
        pairs = own_import.pair(places, theirs, ours)
        keys = {
            "track": pairs,
            "album": own_import._parents(pairs, theirs, ours, 5),
            "artist": own_import._parents(pairs, theirs, ours, 6),
        }
        for server, key, kind, rating, rated_at, plays, skips, played_at in data.get("states", []):
            mine = keys.get(kind, {}).get(key) if server == library else None
            if mine is None:
                continue
            now = got.setdefault(mine, [None, None, 0, 0, None])
            if rating is not None and (
                now[0] is None or (_when(rated_at) or dt.datetime.min) > (now[1] or dt.datetime.min)
            ):
                now[0], now[1] = float(rating), _when(rated_at)
            now[2], now[3] = max(now[2], plays or 0), max(now[3], skips or 0)
            if played_at and (now[4] is None or _when(played_at) > now[4]):
                now[4] = _when(played_at)
    changed = 0
    items = list(got.items())
    for start in range(0, len(items), CHUNK):
        part = items[start : start + CHUNK]
        result = await db.execute(
            text(
                """
                UPDATE user_item_state o SET
                  user_rating = COALESCE(o.user_rating, m.rating),
                  last_rated_at = CASE WHEN o.user_rating IS NULL AND m.rating IS NOT NULL
                                       THEN m.rated_at ELSE o.last_rated_at END,
                  view_count = GREATEST(o.view_count, m.plays),
                  skip_count = GREATEST(o.skip_count, m.skips),
                  last_viewed_at = GREATEST(o.last_viewed_at, m.played_at)
                FROM unnest(
                  CAST(:keys AS bigint[]), CAST(:ratings AS float[]),
                  CAST(:rated AS timestamptz[]), CAST(:plays AS int[]), CAST(:skips AS int[]),
                  CAST(:played AS timestamptz[])
                ) AS m(key, rating, rated_at, plays, skips, played_at)
                WHERE o.user_id = :user AND o.library_id = :own AND o.item_key = m.key
                """
            ),
            {
                "user": user.id,
                "own": own.id,
                "keys": [k for k, _ in part],
                "ratings": [v[0] for _, v in part],
                "rated": [v[1] for _, v in part],
                "plays": [v[2] for _, v in part],
                "skips": [v[3] for _, v in part],
                "played": [v[4] for _, v in part],
            },
        )
        changed += result.rowcount or 0  # type: ignore[attr-defined]
    return changed


_LISTEN = (
    "source", "artist_name", "album_name", "track_name", "artist_key", "album_key",
    "track_key", "duration_ms", "artist_mbid", "release_mbid", "recording_mbid", "client",
    "address", "network", "location", "country_code", "continent_code",
)  # fmt: skip


async def _listens(db: AsyncSession, user: User, listens: list[dict[str, Any]]) -> int:
    count = select(func.count()).select_from(Listen).where(Listen.user_id == user.id)
    before = await db.scalar(count) or 0
    for start in range(0, len(listens), CHUNK):
        rows = [
            {"user_id": user.id, "listened_at": _when(x["listened_at"])}
            | {name: x.get(name) for name in _LISTEN}
            for x in listens[start : start + CHUNK]
        ]
        await db.execute(insert(Listen).on_conflict_do_nothing(), rows)
    return (await db.scalar(count) or 0) - before


def _linked(artists: list[dict[str, Any]], match: Matcher) -> list[dict[str, Any]]:
    """The artists as they were, each linked to the library's artist of that name here."""
    out = []
    for a in artists or []:
        kept = {k: v for k, v in a.items() if k not in ("server_id", "rating_key")}
        found = match(str(a.get("name") or ""))
        ref = found.refs[0] if found else None
        out.append(
            kept | {"library_id": ref[0] if ref else None, "item_key": ref[1] if ref else None}
        )
    return out


def _gig_key(date: Any, venue: Any, city: Any, artists: Any) -> tuple[Any, ...]:
    first = (artists[0].get("name") if artists else "") or ""
    return (str(date), (venue or "").lower(), (city or "").lower(), first.lower())


async def _gigs(db: AsyncSession, user: User, gigs: list[dict[str, Any]], match: Matcher) -> int:
    here = list(await db.scalars(select(Gig).where(Gig.user_id == user.id)))
    refs = {(g.source, g.source_ref) for g in here if g.source_ref}
    known = {_gig_key(g.date, g.venue, g.city, g.artists) for g in here}
    added = 0
    for x in gigs:
        key = _gig_key(x["date"], x.get("venue"), x.get("city"), x.get("artists"))
        if (x.get("source_ref") and (x["source"], x["source_ref"]) in refs) or key in known:
            continue
        known.add(key)
        db.add(
            Gig(
                user_id=user.id,
                date=_day(x["date"]),
                artists=_linked(x.get("artists") or [], match),
                setlists=x.get("setlists") or [],
                source=x.get("source") or "manual",
                created_at=_when(x.get("created_at")) or dt.datetime.now(dt.UTC),
                **{
                    name: x.get(name)
                    for name in (
                        "name",
                        "venue",
                        "city",
                        "country",
                        "latitude",
                        "longitude",
                        "place_precision",
                        "notes",
                        "source_ref",
                        "url",
                    )
                },
            )
        )
        added += 1
    return added


_SHOW = (
    "name", "festival", "start_time", "status", "venue", "city", "region", "country",
    "latitude", "longitude", "distance_km", "ticket_url", "seller", "page_url", "price_min",
    "price_max", "currency",
)  # fmt: skip


async def _shows(db: AsyncSession, user: User, shows: list[dict[str, Any]], match: Matcher) -> int:
    """Upcoming gigs: new ones added; one already here keeps what it has and gets the star
    and the ticket it had there. How many were added or got one."""
    here = {
        (s.source, s.source_id): s
        for s in await db.scalars(select(LiveShow).where(LiveShow.user_id == user.id))
    }
    touched = 0
    for x in shows:
        starred, ticket = _when(x.get("starred_at")), _when(x.get("ticket_at"))
        now = here.get((x["source"], x["source_id"]))
        if now is not None:
            if (starred and not now.starred_at) or (ticket and not now.ticket_at):
                now.starred_at, now.ticket_at = now.starred_at or starred, now.ticket_at or ticket
                touched += 1
            continue
        show = LiveShow(
            user_id=user.id,
            source=x["source"],
            source_id=x["source_id"],
            start_date=_day(x["start_date"]),
            end_date=_day(x.get("end_date")),
            performers=x.get("performers") or [],
            artists=_linked(x.get("artists") or [], match),
            fetched_at=_when(x.get("fetched_at")) or dt.datetime.now(dt.UTC),
            starred_at=starred,
            ticket_at=ticket,
            **{name: x.get(name) for name in _SHOW},
        )
        db.add(show)
        here[x["source"], x["source_id"]] = show
        touched += 1
    return touched


async def take_in(db: AsyncSession, user: User, data: dict[str, Any]) -> dict[str, int]:
    """Take the export in for this person. Returns what came: items that got a rating or
    plays, listens and gigs added, upcoming gigs added or starred. Commits."""
    if data.get("format") != FORMAT or data.get("version") != 1:
        raise NotAnExport(
            "This isn't a Plekstender export (backend/scripts/plekstender-export.sql)"
        )
    if not data.get("found"):
        raise NotAnExport(f"Nobody is called {data.get('user')!r} in that Plekstender")
    came = {"items": 0, "listens": 0, "gigs": 0, "upcoming": 0, "no_library": 0}
    own = await own_library.find(db)
    connected = own is not None and await db.scalar(
        select(LibraryConnection.id).where(
            LibraryConnection.user_id == user.id, LibraryConnection.library_id == own.id
        )
    )
    if own is not None and connected:
        came["items"] = await _states(db, user, own, data)
    else:
        came["no_library"] = 1
    came["listens"] = await _listens(db, user, data.get("listens") or [])
    await db.flush()
    match = await library_matcher(db, user.id)
    came["gigs"] = await _gigs(db, user, data.get("gigs") or [], match)
    came["upcoming"] = await _shows(db, user, data.get("live_shows") or [], match)
    if came["listens"]:
        # Before the plays are committed, so they're never seen uncompared.
        await mark_duplicates(db, user.id)
    await db.commit()
    if came["listens"]:
        await refresh_listen_counts(db, user.id)
        await db.commit()
    return came
