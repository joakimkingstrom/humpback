"""Bringing over what people have on a Plex library to the library of Humpback's own: the
one-off step from Plex to standing alone.

Both libraries are in the same tables, so nothing is asked of Plex: the last sync's mirror is
read. A track here is the Plex track with the same file (Plex's path for it, through the
server's folder mapping, is this library's path), or failing that the one track with the same
artist, album and title. Albums and artists follow their tracks.

For each person with both libraries, what they had there comes here: the rating (unless
they've rated it here since), the play and skip counts (the higher of the two) and when it
was last played. Nothing is taken away, here or there, so it can be run again: after a sync
of Plex, or once more files have been read.

The plays themselves need no bringing over: the listening history is one for all sources,
and matches whichever library has the track.

Playlists are the one thing asked of Plex itself, since they're kept there and not in the
mirror: each person's audio playlists are read with their own connection, and made here with
the tracks that are here too, in the same order. One whose name the person already has here
is left alone, so this too can be run again. Someone whose Plex can't be reached is skipped.

Radio stations people made for the Plex library come over as well: the same station on
this library, with what it plays from (an artist, an album, a track) and what it leaves out
(artists, genres, styles, moods) pointed at the same things here. One that plays from
something that isn't here, or from one of Humpback's playlists (those are each library's
own), is left behind; so is one whose name the person already has here. The ready-made
stations aren't copied: every library gets its own.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

import httpx
from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_playlists
from humpback.config import Settings
from humpback.db.models import (
    Album,
    OwnPlaylist,
    PlexServer,
    RadioStation,
    Tag,
    Track,
    UserItemState,
    UserServer,
)
from humpback.plex.server import client_for
from humpback.plex.tv import PlexError
from humpback.security.crypto import DecryptionError
from humpback.sync.parse import normalise_title

log = logging.getLogger(__name__)

CHUNK = 20000
_COPY = text(
    """
    UPDATE user_item_state o SET
        user_rating = COALESCE(o.user_rating, p.user_rating),
        last_rated_at = CASE WHEN o.user_rating IS NULL THEN p.last_rated_at
                             ELSE o.last_rated_at END,
        view_count = GREATEST(o.view_count, p.view_count),
        skip_count = GREATEST(o.skip_count, p.skip_count),
        last_viewed_at = GREATEST(o.last_viewed_at, p.last_viewed_at)
    FROM unnest(CAST(:theirs AS bigint[]), CAST(:ours AS bigint[])) AS m(theirs, ours)
    JOIN user_item_state p ON p.server_id = :plex AND p.rating_key = m.theirs
    WHERE o.server_id = :own AND o.rating_key = m.ours AND o.user_id = p.user_id
      AND (p.user_rating IS NOT NULL OR p.view_count > 0 OR p.skip_count > 0)
    """
)


async def _tracks(db: AsyncSession, server_id: int) -> list[Any]:
    rows = await db.execute(
        select(
            Track.rating_key,
            Track.file_path,
            Track.artist_key,
            Track.title_norm,
            Album.title,
            Track.album_rating_key,
            Track.artist_rating_key,
        )
        .outerjoin(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .where(Track.server_id == server_id)
    )
    return list(rows.all())


def _named(row: Any) -> tuple[str, str, str]:
    return (row[2] or "", normalise_title(row[4] or ""), row[3] or "")


def pair(plex: PlexServer, theirs: list[Any], ours: list[Any]) -> dict[int, int]:
    """Plex's track → ours: by the file, else by the names where that's one track on each
    side."""
    by_path = {row[1]: row[0] for row in ours if row[1]}
    there, here = plex.plex_path_prefix, plex.local_path_prefix
    pairs: dict[int, int] = {}
    for row in theirs:
        path = row[1]
        if path and there and here and path.startswith(there.rstrip("/") + "/"):
            path = here.rstrip("/") + path[len(there.rstrip("/")) :]
        if path in by_path:
            pairs[row[0]] = by_path[path]
    taken = set(pairs.values())
    names_here = Counter(_named(row) for row in ours)
    names_there = Counter(_named(row) for row in theirs)
    by_name = {_named(row): row[0] for row in ours if row[0] not in taken}
    for row in theirs:
        name = _named(row)
        if row[0] in pairs or not all(name) or names_here[name] != 1 or names_there[name] != 1:
            continue
        if name in by_name:
            pairs[row[0]] = by_name[name]
    return pairs


def _parents(
    pairs: dict[int, int], theirs: list[Any], ours: list[Any], column: int
) -> dict[int, int]:
    """Plex's album (or artist) → ours: the one most of its paired tracks are on."""
    ours_of = {row[0]: row[column] for row in ours}
    votes: dict[int, Counter[int]] = {}
    for row in theirs:
        mine = ours_of.get(pairs.get(row[0], -1))
        if row[column] is not None and mine is not None:
            votes.setdefault(row[column], Counter())[mine] += 1
    return {parent: counted.most_common(1)[0][0] for parent, counted in votes.items()}


async def from_plex(
    db: AsyncSession, own: PlexServer, plex: PlexServer
) -> tuple[dict[str, int], dict[int, int], dict[int, int]]:
    """Bring over what people have on `plex`'s library. Returns how much matched and how many
    ratings and play counts came over; which track there is which here (for the playlists);
    and the same for every item, albums and artists too (for the stations). The caller
    commits."""
    theirs, ours = await _tracks(db, plex.id), await _tracks(db, own.id)
    tracks = pair(plex, theirs, ours)
    matched = {
        **tracks,
        **_parents(tracks, theirs, ours, 5),
        **_parents(tracks, theirs, ours, 6),
    }
    before = await _carried(db, own.id)
    keys = list(matched.items())
    for start in range(0, len(keys), CHUNK):
        part = keys[start : start + CHUNK]
        await db.execute(
            _COPY,
            {
                "theirs": [k for k, _ in part],
                "ours": [k for _, k in part],
                "plex": plex.id,
                "own": own.id,
            },
        )
    after = await _carried(db, own.id)
    counts = {
        "tracks": len(theirs),
        "matched": len(tracks),
        "ratings": after[0] - before[0],
        "played": after[1] - before[1],
    }
    return counts, tracks, matched


async def playlists_from_plex(
    db: AsyncSession,
    settings: Settings,
    http: httpx.AsyncClient,
    own: PlexServer,
    plex: PlexServer,
    tracks: dict[int, int],
) -> int:
    """Each person's Plex playlists, made here from the tracks that are here too (`tracks`:
    Plex's track → ours). Returns how many were made. The caller commits."""
    here = set(await db.scalars(select(UserServer.user_id).where(UserServer.server_id == own.id)))
    theirs = await db.scalars(
        select(UserServer).where(
            UserServer.server_id == plex.id, UserServer.connection_kind != "own"
        )
    )
    made = 0
    for us in list(theirs):
        if us.user_id not in here:
            continue
        have = {
            title.casefold()
            for title in await db.scalars(
                select(OwnPlaylist.title).where(
                    OwnPlaylist.server_id == own.id, OwnPlaylist.user_id == us.user_id
                )
            )
        }
        try:
            client = client_for(settings, http, us)
            for playlist in await client.audio_playlists():
                title = str(playlist.get("title") or "").strip()
                if not title or title[:200].casefold() in have:
                    continue
                keys = await client.playlist_rating_keys(int(playlist["ratingKey"]))
                ours = [tracks[k] for k in keys if k in tracks]
                if not ours:
                    continue
                key = await own_playlists.create(db, own.id, us.user_id, title, ours)
                summary = str(playlist.get("summary") or "").strip()
                if summary:
                    await own_playlists.rename(db, own.id, us.user_id, key, title, summary)
                have.add(title[:200].casefold())
                made += 1
        except (PlexError, httpx.HTTPError, DecryptionError, KeyError, ValueError) as exc:
            log.warning("playlists of user %s not read from Plex: %s", us.user_id, exc)
    return made


async def stations_from_plex(
    db: AsyncSession, own: PlexServer, plex: PlexServer, matched: dict[int, int]
) -> int:
    """Each person's own radio stations on the Plex library, made on this one (`matched`:
    an item's key there → its key here). Returns how many were made. The caller commits."""
    tags = {
        (kind, name.casefold()): tag_id
        for tag_id, kind, name in await db.execute(
            select(Tag.id, Tag.kind, Tag.name).where(Tag.server_id == own.id)
        )
    }
    mine = {
        us.user_id: us
        for us in await db.scalars(select(UserServer).where(UserServer.server_id == own.id))
    }
    theirs = await db.execute(
        select(RadioStation, UserServer.user_id)
        .join(UserServer, UserServer.id == RadioStation.user_server_id)
        .where(UserServer.server_id == plex.id, RadioStation.ready_made.is_(None))
        .order_by(RadioStation.position, RadioStation.id)
    )
    have: dict[int, set[str]] = {}
    last: dict[int, int] = {}
    made = 0
    for station, user_id in theirs.all():
        us = mine.get(user_id)
        if us is None:
            continue
        if user_id not in have:
            rows = (
                await db.execute(
                    select(RadioStation.name, RadioStation.position).where(
                        RadioStation.user_server_id == us.id
                    )
                )
            ).all()
            have[user_id] = {name.casefold() for name, _ in rows}
            last[user_id] = max((position for _, position in rows), default=-1)
        if station.name.casefold() in have[user_id]:
            continue
        spec = dict(station.spec)
        source = dict(spec.get("source") or {})
        if source.get("kind") in ("artist", "album", "song"):
            here = matched.get(int(source.get("ref") or 0))
            if here is None:
                continue
            source["ref"] = here
        elif source.get("kind") == "playlist":
            continue
        left_out = []
        for item in spec.get("left_out") or []:
            if item.get("kind") == "artist":
                key = matched.get(int(item.get("key") or 0))
            else:
                key = tags.get((item.get("kind"), str(item.get("name") or "").casefold()))
            if key is not None:
                left_out.append({**item, "key": key})
        last[user_id] += 1
        db.add(
            RadioStation(
                user_server_id=us.id,
                name=station.name,
                picture=station.picture,
                picture_colours=station.picture_colours,
                spec={**spec, "source": source, "left_out": left_out},
                rules=dict(station.rules),
                position=last[user_id],
            )
        )
        have[user_id].add(station.name.casefold())
        made += 1
    return made


async def _carried(db: AsyncSession, server_id: int) -> tuple[int, int]:
    """(ratings, items with plays) on the library, everyone's together."""
    row = (
        await db.execute(
            select(text("count(user_rating)"), text("count(*) FILTER (WHERE view_count > 0)"))
            .select_from(UserItemState)
            .where(UserItemState.server_id == server_id)
        )
    ).one()
    return int(row[0]), int(row[1])
