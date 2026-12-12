"""MOAR!: one more song, right after the playing one (and any MOAR! added before it).

Either another song by the playing artist (from the deep cuts to the favourites, by where the
person's slider is: popularity and their ratings together), or one that sounds like it (one
of the closest few, at random, not always the very closest: by Humpback's own analysis of
the sound for a library of its own, by Plex's for a Plex library). What it
adds is remembered and left out for 30 days. The client puts the song in the queue (in order,
after the right item).
"""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import MoarAdded, Track, UserServer
from humpback.library.queries import visible
from humpback.player.own_ears import OwnEars
from humpback.plex.server import PlexServerClient
from humpback.plex.tv import PlexError

KEEP = dt.timedelta(days=30)
CLOSEST = 3  # by the artist: one of the few nearest the slider's spot
ALIKE = 8  # sounds like it: one of the closest few (not the very closest)


@dataclass(frozen=True)
class Pick:
    rating_key: int
    title: str
    artist: str | None


async def seen(db: AsyncSession, user_id: int, server_id: int) -> set[int]:
    """What MOAR! added for them lately (older ones are forgotten here)."""
    await db.execute(
        delete(MoarAdded).where(
            MoarAdded.user_id == user_id, MoarAdded.added_at < dt.datetime.now(dt.UTC) - KEEP
        )
    )
    return set(
        await db.scalars(
            select(MoarAdded.rating_key).where(
                MoarAdded.user_id == user_id, MoarAdded.server_id == server_id
            )
        )
    )


async def remember(db: AsyncSession, user_id: int, server_id: int, rating_key: int) -> None:
    stmt = insert(MoarAdded).values(
        user_id=user_id, server_id=server_id, rating_key=rating_key, added_at=func.now()
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "server_id", "rating_key"], set_={"added_at": func.now()}
        )
    )


async def forget(db: AsyncSession, user_id: int, server_id: int) -> None:
    await db.execute(
        delete(MoarAdded).where(MoarAdded.user_id == user_id, MoarAdded.server_id == server_id)
    )


def nearest_the_spot(songs: list[tuple[int, int | None, float | None]], at: float) -> list[int]:
    """By the artist: each song's place from the deep cuts (0) to the favourites (1), its
    popularity rank among them, with the person's rating (0 to 10) counting as much where
    there is one; the few nearest `at`. Songs are (key, popularity, rating)."""
    if not songs:
        return []
    by_pop = sorted(songs, key=lambda s: (s[1] or 0, s[0]))
    n = len(by_pop)
    place: dict[int, float] = {}
    for i, (key, _, rating) in enumerate(by_pop):
        rank = i / (n - 1) if n > 1 else 0.5
        place[key] = (rank + rating / 10) / 2 if rating is not None else rank
    return sorted(place, key=lambda k: (abs(place[k] - at), k))[:CLOSEST]


async def pick(
    db: AsyncSession,
    client: PlexServerClient,
    us: UserServer,
    user_id: int,
    playing: int,
    mode: Literal["artist", "alike"],
    at: float,
    exclude: set[int],
    rng: random.Random | None = None,
    own: OwnEars | None = None,
) -> Pick | None:
    """The song MOAR! adds (remembered), or None when there's nothing new. Sounding alike
    goes by our own analysis when `own` is given (a library of Humpback's own, or the
    person chose it), else by Plex's; and falls back to the artist when neither has
    analysed the song."""
    rng = rng or random.Random()  # noqa: S311 - picking songs, not secrets
    song = await db.get(Track, (us.server_id, playing))
    if song is None:
        return None
    left_out = exclude | await seen(db, user_id, us.server_id) | {playing}
    found: Pick | None = None
    if mode == "alike":
        if own is not None:
            found = await _alike_ours(db, own, song, left_out, rng)
        if found is None:
            found = await _alike(client, song, left_out, rng)
    if found is None:
        found = await _by_artist(db, us, user_id, song, left_out, at, rng)
    if found is not None:
        await remember(db, user_id, us.server_id, found.rating_key)
    await db.commit()
    return found


async def _by_artist(
    db: AsyncSession,
    us: UserServer,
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
                    Track.server_id == us.server_id,
                    Track.rating_key.in_(left_out),
                    Track.artist_key == song.artist_key,
                )
            )
        )
    state, cond, where = visible(Track, user_id, us)
    rows = (
        await db.execute(
            select(Track.rating_key, Track.popularity, state.user_rating, Track.title_norm)
            .join(state, cond)
            .where(
                *where,
                Track.artist_key == song.artist_key,
                Track.title_norm.not_in(titles),  # (nor another version of one of them)
                Track.rating_key.not_in(left_out) if left_out else Track.rating_key.is_not(None),
            )
        )
    ).all()
    # One of each song (versions of it count once: the most popular).
    best: dict[str, tuple[int, int | None, float | None]] = {}
    for key, popularity, rating, title in rows:
        have = best.get(title)
        if have is None or (popularity or 0) > (have[1] or 0):
            best[title] = (key, popularity, rating)
    keys = nearest_the_spot(list(best.values()), at)
    if not keys:
        return None
    chosen = await db.get(Track, (us.server_id, rng.choice(keys)))
    if chosen is None:
        return None
    return Pick(chosen.rating_key, chosen.title, chosen.original_title or await _artist(db, chosen))


async def _artist(db: AsyncSession, track: Track) -> str | None:
    from humpback.db.models import Artist

    if track.artist_rating_key is None:
        return None
    artist = await db.get(Artist, (track.server_id, track.artist_rating_key))
    return artist.title if artist else None


async def _alike_ours(
    db: AsyncSession, own: OwnEars, song: Track, left_out: set[int], rng: random.Random
) -> Pick | None:
    """One that sounds like it by our own analysis: the closest few (one of each title),
    never just the very closest."""
    near = [key for key in await own.nearest(song.rating_key) if key not in left_out]
    if not near:
        return None
    tracks = {
        t.rating_key: t
        for t in await db.scalars(
            select(Track).where(Track.server_id == song.server_id, Track.rating_key.in_(near))
        )
    }
    titles = {song.title_norm}
    candidates: list[Track] = []
    for key in near:
        track = tracks.get(key)
        if track is None or track.title_norm in titles:
            continue
        titles.add(track.title_norm)
        candidates.append(track)
        if len(candidates) == ALIKE:
            break
    if not candidates:
        return None
    chosen = rng.choice(candidates[1:] if len(candidates) > 1 else candidates)
    return Pick(chosen.rating_key, chosen.title, chosen.original_title or await _artist(db, chosen))


async def _alike(
    client: PlexServerClient, song: Track, left_out: set[int], rng: random.Random
) -> Pick | None:
    try:
        near = await client.nearest(song.rating_key, limit=30)
    except PlexError:
        return None
    candidates: list[Pick] = []
    titles = {song.title_norm}
    for item in near:
        try:
            key = int(item.get("ratingKey") or 0)
        except TypeError, ValueError:
            continue
        title = str(item.get("title") or "")
        if item.get("type") != "track" or not key or key in left_out or not title:
            continue
        norm = title.strip().lower()
        if norm in titles:
            continue
        titles.add(norm)
        artist = item.get("originalTitle") or item.get("grandparentTitle")
        candidates.append(Pick(key, title, str(artist) if artist else None))
    if not candidates:
        return None
    # Never just the very closest (it'd keep adding the same few): one of the next few.
    pool = candidates[1:ALIKE] if len(candidates) > 1 else candidates
    return rng.choice(pool)
