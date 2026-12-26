"""My library: a person's own part of the server's library, made and changed
(humpback.my_library). Everything here is the signed-in person's alone, and only a library of
Humpback's own has it."""

from __future__ import annotations

import random

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import my_library, own_library
from humpback.api.deps import DbDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import (
    MyLibraryArtistOut,
    MyLibraryChoiceIn,
    MyLibraryDegreeOut,
    MyLibraryExampleOut,
    MyLibraryExamplesIn,
    MyLibraryIn,
    MyLibraryOnIn,
    MyLibraryOut,
    MyLibraryPlaceOut,
    MyLibraryPreviewOut,
    MyLibraryRadiosIn,
)
from humpback.db.models import (
    Album,
    Artist,
    LibraryConnection,
    MyLibrary,
    MyLibraryArtist,
    SoniversePoint,
    Track,
    TrackAnalysis,
    User,
)
from humpback.federation.shared import FRIENDS
from humpback.library.queries import visible

router = APIRouter(prefix="/api/libraries/{library_id}/my-library", tags=["my library"])

NONE_YET = "You haven't made a library of your own yet."
# An example is one of an artist's this many best known tracks, none shorter than this.
BEST_KNOWN = 5
SHORTEST_MS = 60_000


async def _own(db: AsyncSession, user: User, library_id: int) -> LibraryConnection:
    conn = await get_connection(db, user, library_id)
    if conn.server.kind != own_library.KIND:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only a library from music folders can have one."
        )
    return conn


async def _made(db: AsyncSession, conn: LibraryConnection) -> MyLibrary:
    """Their library, to change (404 when there's none)."""
    row = await my_library.kept(db, conn, change=True)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NONE_YET)
    return row


async def _tracks(db: AsyncSession, user_id: int, conn: LibraryConnection) -> dict[int, int]:
    """How many tracks each of the server's own artists has."""
    state, cond, where = visible(Track, user_id, conn)
    rows = await db.execute(
        select(Track.artist_item_key, func.count())
        .join(state, cond)
        .where(*where, Track.artist_item_key.is_not(None), Track.section_key.not_in(FRIENDS))
        .group_by(Track.artist_item_key)
    )
    return {key: count for key, count in rows.all() if key is not None}


async def _out(db: AsyncSession, conn: LibraryConnection, row: MyLibrary | None) -> MyLibraryOut:
    artists = tracks = 0
    if row is not None:
        members = (
            MyLibraryArtist.user_id == conn.user_id,
            MyLibraryArtist.library_id == conn.library_id,
            MyLibraryArtist.beyond == 0,
        )
        artists = await db.scalar(select(func.count()).where(*members)) or 0
        tracks = (
            await db.scalar(
                select(func.count()).where(
                    Track.library_id == conn.library_id,
                    Track.section_key.not_in(FRIENDS),
                    Track.artist_item_key.in_(
                        select(MyLibraryArtist.artist_item_key).where(*members)
                    ),
                )
            )
            or 0
        )
    return MyLibraryOut(
        made=row is not None,
        on=conn.my_library_on,
        rule=my_library.Rule.model_validate(row.rule if row is not None else {}),
        radio_degrees=row.radio_degrees if row is not None else None,
        artists=artists,
        tracks=tracks,
    )


@router.get("", response_model=MyLibraryOut)
async def get_my_library(library_id: int, db: DbDep, user: UserDep) -> MyLibraryOut:
    """Your own part of the library: what's in it, and whether it's what you see."""
    conn = await _own(db, user, library_id)
    return await _out(db, conn, await my_library.kept(db, conn))


@router.put("", response_model=MyLibraryOut)
async def save_my_library(
    library_id: int, body: MyLibraryIn, db: DbDep, user: UserDep
) -> MyLibraryOut:
    """Make it, or change what's in it."""
    conn = await _own(db, user, library_id)
    on = body.on if body.on is not None else conn.my_library_on or not conn.my_library_made
    row = await my_library.save(db, conn, body.rule, body.radio_degrees)
    if on != conn.my_library_on:
        await my_library.show(db, conn, on)
    out = await _out(db, conn, row)
    await db.commit()
    return out


@router.delete("", response_model=MyLibraryOut)
async def remove_my_library(library_id: int, db: DbDep, user: UserDep) -> MyLibraryOut:
    """Forget it, to start over: you see the server's library. Nothing you've played, rated,
    or put in a playlist changes."""
    conn = await _own(db, user, library_id)
    await my_library.remove(db, conn)
    await db.commit()
    return await _out(db, conn, None)


@router.put("/on", response_model=MyLibraryOut)
async def show_my_library(
    library_id: int, body: MyLibraryOnIn, db: DbDep, user: UserDep
) -> MyLibraryOut:
    """See My library, or this server's. (`PUT …/shared` switches to everything, or to a
    friend's.) The choice goes for all your devices."""
    conn = await _own(db, user, library_id)
    if not await my_library.show(db, conn, body.on):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NONE_YET)
    await db.commit()
    return await _out(db, conn, await my_library.kept(db, conn))


@router.put("/radios", response_model=MyLibraryOut)
async def set_radios(
    library_id: int, body: MyLibraryRadiosIn, db: DbDep, user: UserDep
) -> MyLibraryOut:
    """How far outside My library radios and DJs go."""
    conn = await _own(db, user, library_id)
    row = await _made(db, conn)
    row.radio_degrees = body.radio_degrees
    await my_library.refresh(db, row)
    out = await _out(db, conn, row)
    await db.commit()
    return out


@router.get("/artists", response_model=list[MyLibraryArtistOut])
async def artists_to_choose(library_id: int, db: DbDep, user: UserDep) -> list[MyLibraryArtistOut]:
    """All the server's own artists, with their genres, the best known first: what the wizard
    and My library's page choose from. (Where each is on the map: `…/soniverse?whole=true`.)"""
    conn = await _own(db, user, library_id)
    tracks = await _tracks(db, user.id, conn)
    sounds = await my_library.sounds_of(db, conn.library_id)
    rows = await db.execute(
        select(
            Artist.item_key,
            Artist.title,
            Artist.thumb,
            Artist.popularity,
            SoniversePoint.genre,
            SoniversePoint.style,
        )
        .outerjoin(
            SoniversePoint,
            (SoniversePoint.library_id == Artist.library_id)
            & (SoniversePoint.artist_item_key == Artist.item_key),
        )
        .where(Artist.library_id == conn.library_id, Artist.section_key.not_in(FRIENDS))
        .order_by(Artist.popularity.desc().nulls_last(), Artist.title, Artist.item_key)
    )
    return [
        MyLibraryArtistOut(
            key=key,
            name=name,
            thumb=thumb,
            tracks=tracks[key],
            genres=list(my_library.genres_of(genre, style)) if genre is not None else [],
            style=style,
            popularity=popularity,
            alike=len(sounds.alike(key)),
        )
        for key, name, thumb, popularity, genre, style in rows.all()
        if key in tracks
    ]


@router.put("/artists/{item_key}", response_model=MyLibraryOut)
async def choose_artist(
    library_id: int, item_key: int, body: MyLibraryChoiceIn, db: DbDep, user: UserDep
) -> MyLibraryOut:
    """Add an artist to My library, or leave them out (alone, or with those who sound a lot
    like them). What's chosen by hand always wins."""
    conn = await _own(db, user, library_id)
    row = await _made(db, conn)
    artist = await db.get(Artist, (conn.library_id, item_key))
    if artist is None or artist.section_key in FRIENDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    rule = my_library.choose(my_library.Rule.model_validate(row.rule), item_key, body.choice)
    row.rule = rule.model_dump()
    await my_library.refresh(db, row)
    out = await _out(db, conn, row)
    await db.commit()
    return out


@router.post(
    "/preview",
    response_model=MyLibraryPreviewOut,
    dependencies=[rate_limit("my-library-preview", limit=120, window=60)],
)
async def preview(
    library_id: int, body: my_library.Rule, db: DbDep, user: UserDep
) -> MyLibraryPreviewOut:
    """What a rule comes to, before it's saved: where it puts every artist and why, and how
    much each degree gives."""
    conn = await _own(db, user, library_id)
    tracks = await _tracks(db, user.id, conn)
    places = my_library.work_out(body, await my_library.sounds_of(db, conn.library_id))
    degrees = []
    for degree in range(my_library.MOST_DEGREES + 1):
        inside = my_library.within(body.model_copy(update={"degrees": degree}), places)
        degrees.append(
            MyLibraryDegreeOut(
                degree=degree,
                artists=sum(key in tracks for key in inside),
                tracks=sum(tracks.get(key, 0) for key in inside),
            )
        )
    return MyLibraryPreviewOut(
        artists=[
            MyLibraryPlaceOut(key=key, degree=p.degree, why=p.why, like=p.like)
            for key, p in sorted(places.items())
            if key in tracks
        ],
        degrees=degrees,
    )


@router.post(
    "/examples",
    response_model=list[MyLibraryExampleOut],
    dependencies=[rate_limit("my-library-examples", limit=60, window=60)],
)
async def examples(
    library_id: int, body: MyLibraryExamplesIn, db: DbDep, user: UserDep
) -> list[MyLibraryExampleOut]:
    """Tracks to hear what a rule sounds like, as varied as can be, each by another artist
    (none by those of `avoid`, while there are others). Fewer when it has too few artists."""
    conn = await _own(db, user, library_id)
    rng = random.Random()  # noqa: S311 - picking tracks, not secrets
    sounds = await my_library.sounds_of(db, conn.library_id)
    inside = my_library.within(body.rule, my_library.work_out(body.rule, sounds))
    shown = set(
        await db.scalars(
            select(Track.artist_item_key).where(
                Track.library_id == conn.library_id, Track.item_key.in_(body.avoid)
            )
        )
    )
    styles: dict[int, str | None] = {
        key: style
        for key, style in await db.execute(
            select(SoniversePoint.artist_item_key, SoniversePoint.style).where(
                SoniversePoint.library_id == conn.library_id
            )
        )
    }
    order = my_library.varied(inside - shown, sounds, styles, rng)
    order += my_library.varied(inside & shown, sounds, styles, rng)
    out: list[MyLibraryExampleOut] = []
    # (A few more artists than asked for at a time: some have nothing long enough.)
    step = body.count * 3
    for start in range(0, len(order), step):
        some = order[start : start + step]
        found = await _best_known(db, user.id, conn, some, body.avoid)
        for key in some:
            if len(out) < body.count and key in found:
                track, artist, album, energy = rng.choice(found[key])
                out.append(
                    MyLibraryExampleOut(
                        item_key=track.item_key,
                        title=track.title,
                        artist_key=key,
                        artist=artist,
                        album=album.title if album else None,
                        thumb=album.thumb if album else None,
                        style=styles.get(key),
                        duration_ms=track.duration_ms,
                        start_ms=my_library.liveliest(energy, track.duration_ms),
                    )
                )
        if len(out) == body.count:
            break
    return out


async def _best_known(
    db: AsyncSession, user_id: int, conn: LibraryConnection, artists: list[int], avoid: list[int]
) -> dict[int, list[tuple[Track, str, Album | None, str | None]]]:
    """Each artist's best known tracks, with the artist's name, the album, and the energy
    along it (when that's drawn)."""
    state, cond, where = visible(Track, user_id, conn)
    ranked = (
        select(
            Track.item_key,
            func.row_number()
            .over(
                partition_by=Track.artist_item_key,
                order_by=(Track.popularity.desc().nulls_last(), Track.item_key),
            )
            .label("place"),
        )
        .join(state, cond)
        .where(
            *where,
            Track.artist_item_key.in_(artists),
            Track.section_key.not_in(FRIENDS),
            Track.item_key.not_in(avoid),
            Track.duration_ms >= SHORTEST_MS,
        )
        .subquery()
    )
    rows = await db.execute(
        select(Track, Artist.title, Album, TrackAnalysis.curves["energy"].astext)
        .join(ranked, ranked.c.item_key == Track.item_key)
        .join(
            Artist,
            (Artist.library_id == Track.library_id) & (Artist.item_key == Track.artist_item_key),
        )
        .outerjoin(
            Album,
            (Album.library_id == Track.library_id) & (Album.item_key == Track.album_item_key),
        )
        .outerjoin(
            TrackAnalysis,
            (TrackAnalysis.library_id == Track.library_id)
            & (TrackAnalysis.item_key == Track.item_key),
        )
        .where(Track.library_id == conn.library_id, ranked.c.place <= BEST_KNOWN)
    )
    out: dict[int, list[tuple[Track, str, Album | None, str | None]]] = {}
    for track, artist, album, energy in rows.all():
        out.setdefault(track.artist_item_key, []).append((track, artist, album, energy))
    return out
