"""MOAR!: one more song, right after the playing one (and any MOAR! added before it).

Either another song by the playing artist (from the deep cuts to the favourites, by where the
person's slider is: popularity and their ratings together), or one that sounds like it (one
of the closest few, at random, not always the very closest: by Humpback's own analysis of
the sound). What it adds is remembered and left out for 30 days. The client puts the song in
the queue (in order, after the right item).
"""

from __future__ import annotations

import datetime as dt
import random
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import my_library
from humpback.db.models import LibraryConnection, MoarAdded, Track
from humpback.library.copies import lesser_copies
from humpback.library.queries import long_enough, visible
from humpback.player.own_ears import OwnEars
from humpback.plex.server import AnyClient
from humpback.ratings import scale as rating_scale
from humpback.ratings.scale import RatingScale

KEEP = dt.timedelta(days=30)
CLOSEST = 3  # by the artist: one of the few nearest the slider's spot
ALIKE = 8  # sounds like it: one of the closest few (not the very closest)


@dataclass(frozen=True)
class Pick:
    item_key: int
    title: str
    artist: str | None


async def seen(db: AsyncSession, user_id: int, library_id: int) -> set[int]:
    """What MOAR! added for them lately (older ones are forgotten here)."""
    await db.execute(
        delete(MoarAdded).where(
            MoarAdded.user_id == user_id, MoarAdded.added_at < dt.datetime.now(dt.UTC) - KEEP
        )
    )
    return set(
        await db.scalars(
            select(MoarAdded.item_key).where(
                MoarAdded.user_id == user_id, MoarAdded.library_id == library_id
            )
        )
    )


async def remember(db: AsyncSession, user_id: int, library_id: int, item_key: int) -> None:
    stmt = insert(MoarAdded).values(
        user_id=user_id, library_id=library_id, item_key=item_key, added_at=func.now()
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "library_id", "item_key"], set_={"added_at": func.now()}
        )
    )


async def forget(db: AsyncSession, user_id: int, library_id: int) -> None:
    await db.execute(
        delete(MoarAdded).where(MoarAdded.user_id == user_id, MoarAdded.library_id == library_id)
    )


def nearest_the_spot(
    songs: list[tuple[int, float | None, float | None]],
    at: float,
    scale: RatingScale | None = None,
    places: Mapping[int, float] | None = None,
) -> list[int]:
    """By the artist: each song's place from the deep cuts (0) to the favourites (1), as it
    is among all the artist's (`places`, 0 to 100: humpback.sync.places), else its popularity
    rank among these, with the person's rating (as they rate: `scale`) counting as much where
    there is one; the few nearest `at`. Songs are (key, popularity, rating)."""
    scale = scale or RatingScale()
    if not songs:
        return []
    by_pop = sorted(songs, key=lambda s: (s[1] or 0, s[0]))
    n = len(by_pop)
    place: dict[int, float] = {}
    for i, (key, _, rating) in enumerate(by_pop):
        rank = i / (n - 1) if n > 1 else 0.5
        if places and key in places:
            rank = places[key] / 100
        place[key] = (rank + scale.share(rating)) / 2 if rating is not None else rank
    return sorted(place, key=lambda k: (abs(place[k] - at), k))[:CLOSEST]


async def pick(
    db: AsyncSession,
    client: AnyClient,
    conn: LibraryConnection,
    user_id: int,
    playing: int,
    mode: Literal["artist", "alike"],
    at: float,
    exclude: set[int],
    rng: random.Random | None = None,
    own: OwnEars | None = None,
) -> Pick | None:
    """The song MOAR! adds (remembered), or None when there's nothing new. Sounding alike
    goes by our own analysis (`own`), and falls back to the artist when the song hasn't
    been analysed."""
    rng = rng or random.Random()  # noqa: S311 - picking songs, not secrets
    song = await db.get(Track, (conn.library_id, playing))
    if song is None:
        return None
    left_out = exclude | await seen(db, user_id, conn.library_id) | {playing}
    found: Pick | None = None
    if mode == "alike":
        if own is not None:
            keep = await my_library.radio_artists(db, conn)
            found = await _alike_ours(db, conn, user_id, own, song, left_out, rng, keep)
    if found is None:
        found = await _by_artist(db, conn, user_id, song, left_out, at, rng)
    if found is not None:
        await remember(db, user_id, conn.library_id, found.item_key)
    await db.commit()
    return found


async def _by_artist(
    db: AsyncSession,
    conn: LibraryConnection,
    user_id: int,
    song: Track,
    left_out: set[int],
    at: float,
    rng: random.Random,
) -> Pick | None:
    if not song.artist_key:
        return None
    # Songs left out count with their other versions (a remaster of one in the queue isn't new).
    titles = {song.title_norm}
    if left_out:
        titles |= set(
            await db.scalars(
                select(Track.title_norm).where(
                    Track.library_id == conn.library_id,
                    Track.item_key.in_(left_out),
                    Track.artist_key == song.artist_key,
                )
            )
        )
    state, cond, where = visible(Track, user_id, conn)
    rows = (
        await db.execute(
            select(Track.item_key, Track.score, state.user_rating, Track.title_norm, Track.place)
            .join(state, cond)
            .where(
                *where,
                Track.artist_key == song.artist_key,
                long_enough(),
                Track.title_norm.not_in(titles),  # (nor another version of one of them)
                Track.item_key.not_in(left_out) if left_out else Track.item_key.is_not(None),
            )
        )
    ).all()
    # One of each song (versions of it count once: the most popular, but not one on a
    # compilation while there's another).
    lesser = await lesser_copies(db, conn, user_id, [r.item_key for r in rows])
    best: dict[str, tuple[int, float | None, float | None]] = {}
    places: dict[int, float] = {}
    for key, popularity, rating, title, place in rows:
        if key in lesser:
            continue
        if place is not None:
            places[key] = place
        have = best.get(title)
        if have is None or (popularity or 0) > (have[1] or 0):
            best[title] = (key, popularity, rating)
    keys = nearest_the_spot(
        list(best.values()), at, await rating_scale.of_user(db, user_id), places
    )
    if not keys:
        return None
    chosen = await db.get(Track, (conn.library_id, rng.choice(keys)))
    if chosen is None:
        return None
    return Pick(chosen.item_key, chosen.title, chosen.original_title or await _artist(db, chosen))


async def _artist(db: AsyncSession, track: Track) -> str | None:
    from humpback.db.models import Artist

    if track.artist_item_key is None:
        return None
    artist = await db.get(Artist, (track.library_id, track.artist_item_key))
    return artist.title if artist else None


async def _alike_ours(
    db: AsyncSession,
    conn: LibraryConnection,
    user_id: int,
    own: OwnEars,
    song: Track,
    left_out: set[int],
    rng: random.Random,
    keep: set[int] | None = None,
) -> Pick | None:
    """One that sounds like it by our own analysis: the closest few (one of each title),
    never just the very closest. `keep`: only by these artists (and the song's own)."""
    near = [key for key in await own.nearest(song.item_key) if key not in left_out]
    if not near:
        return None
    lesser = await lesser_copies(db, conn, user_id, near)
    tracks = {
        t.item_key: t
        for t in await db.scalars(
            select(Track).where(Track.library_id == song.library_id, Track.item_key.in_(near))
        )
    }
    titles = {song.title_norm}
    candidates: list[Track] = []
    for key in near:
        track = tracks.get(key)
        if track is None or key in lesser or track.title_norm in titles:
            continue
        if keep is not None and track.artist_item_key not in keep | {song.artist_item_key}:
            continue
        titles.add(track.title_norm)
        candidates.append(track)
        if len(candidates) == ALIKE:
            break
    if not candidates:
        return None
    chosen = rng.choice(candidates[1:] if len(candidates) > 1 else candidates)
    return Pick(chosen.item_key, chosen.title, chosen.original_title or await _artist(db, chosen))
