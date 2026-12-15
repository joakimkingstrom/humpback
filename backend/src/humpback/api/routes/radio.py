"""Humpback's radio stations (Play → Radios): each person's own, a few ready-made, their
pictures (in a playlist image look), and the next songs for one (humpback.player.radio)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Response, status
from fastapi.responses import Response as RawResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.routes.libraries import connection_client, get_connection
from humpback.api.routes.playlist_art import artist_mbid, sample_covers
from humpback.api.schemas import (
    GuestDjIn,
    PlayerSettings,
    RadioNextIn,
    RadioNextOut,
    RadioStationIn,
    RadioStationOut,
    StationRules,
    StationSource,
    StationSpec,
)
from humpback.db.models import LibraryConnection, PlaylistArtPreset, RadioStation, User
from humpback.history.insights import LONG_UNHEARD_ENOUGH, long_unheard_keys
from humpback.player import guest_dj, radio
from humpback.player.own_ears import OwnEars
from humpback.playlists import images
from humpback.playlists.artwork import ArtStyle
from humpback.playlists.definition import Dials

router = APIRouter(prefix="/api/libraries/{library_id}/radio", tags=["radio"])

# The ready-made stations everyone starts with (working names: renamed in one place, here).
READY_MADE: list[tuple[str, str, int, StationSpec, StationRules]] = [
    (
        "library",
        "Your library, tuned",
        0,
        StationSpec(source=StationSource(kind="library"), dj="bridge"),
        StationRules(),
    ),
    (
        "real",
        "Real radio",
        1,
        StationSpec(source=StationSource(kind="library"), dj="bridge"),
        StationRules(queue="next", skip=False, back=False),
    ),
    (
        "rediscover",
        "Rediscover",
        4,
        StationSpec(source=StationSource(kind="rediscover"), dj="bridge", dials=Dials(rating=1)),
        StationRules(),
    ),
    (
        "unheard",
        "Not heard in 10 years",
        6,
        StationSpec(source=StationSource(kind="unheard"), dj="bridge"),
        StationRules(),
    ),
]
# (Given out before ready_made_given was kept.)
FIRST_READY_MADE = ["library", "real", "rediscover"]
# Not heard in 10 years is listed only with this many songs for it; counted every so often.
UNHEARD_TTL = 600.0
_unheard: dict[tuple[int, int], tuple[float, int]] = {}


async def _unheard_count(db: AsyncSession, conn: LibraryConnection, user_id: int) -> int:
    key = (user_id, conn.id)
    hit = _unheard.get(key)
    if hit and time.monotonic() - hit[0] < UNHEARD_TTL:
        return hit[1]
    keys = await long_unheard_keys(db, user_id, conn.library_id, conn.music_section_keys)
    _unheard[key] = (time.monotonic(), len(keys))
    if len(_unheard) > 256:
        _unheard.pop(next(iter(_unheard)))
    return len(keys)


def _out(s: RadioStation) -> RadioStationOut:
    spec = StationSpec.model_validate(s.spec)
    return RadioStationOut(
        id=s.id,
        name=s.name,
        picture=s.picture,
        picture_preset=s.picture_preset,
        picture_colours=s.picture_colours,
        rules=StationRules.model_validate(s.rules),
        ready_made=s.ready_made,
        **spec.model_dump(),
    )


def _spec(body: RadioStationIn) -> dict[str, object]:
    return StationSpec.model_validate(body.model_dump()).model_dump()


async def _seed(db: AsyncSession, conn: LibraryConnection) -> None:
    """The ready-made stations, each given out once (one added later too, after the others)."""
    given = conn.ready_made_given
    if given is None:
        given = FIRST_READY_MADE if conn.stations_seeded_at is not None else []
    new = [r for r in READY_MADE if r[0] not in given]
    if not new:
        return
    last = await db.scalar(
        select(func.max(RadioStation.position)).where(RadioStation.connection_id == conn.id)
    )
    start = 0 if last is None else last + 1
    for i, (kind, name, picture, spec, rules) in enumerate(new):
        db.add(
            RadioStation(
                connection_id=conn.id,
                name=name,
                picture=picture,
                spec=spec.model_dump(),
                rules=rules.model_dump(),
                ready_made=kind,
                position=start + i,
            )
        )
    conn.ready_made_given = [r[0] for r in READY_MADE]
    conn.stations_seeded_at = conn.stations_seeded_at or dt.datetime.now(dt.UTC)
    await db.commit()


async def _station(db: AsyncSession, conn: LibraryConnection, station_id: int) -> RadioStation:
    found = await db.scalar(
        select(RadioStation).where(
            RadioStation.id == station_id, RadioStation.connection_id == conn.id
        )
    )
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such station")
    return found


@router.get("/stations", response_model=list[RadioStationOut])
async def list_stations(
    library_id: int, db: DbDep, user: UserDep, background: BackgroundTasks
) -> list[RadioStationOut]:
    """The person's stations (Play's sidebar asks as it opens: the library's songs are made
    ready for one then, so the station starts at once)."""
    conn = await get_connection(db, user, library_id)
    _warm(background, user, conn)
    await _seed(db, conn)
    rows = list(
        await db.scalars(
            select(RadioStation)
            .where(RadioStation.connection_id == conn.id)
            .order_by(RadioStation.position, RadioStation.id)
        )
    )
    # Not heard in 10 years: only when there's enough to play.
    unheard = [
        s for s in rows if s.ready_made == "unheard" and s.spec["source"]["kind"] == "unheard"
    ]
    if unheard and await _unheard_count(db, conn, user.id) < LONG_UNHEARD_ENOUGH:
        rows = [s for s in rows if s not in unheard]
    return [_out(s) for s in rows]


@router.post("/stations", response_model=RadioStationOut, status_code=status.HTTP_201_CREATED)
async def create_station(
    library_id: int, body: RadioStationIn, db: DbDep, user: UserDep
) -> RadioStationOut:
    conn = await get_connection(db, user, library_id)
    await _seed(db, conn)
    last = await db.scalar(
        select(func.max(RadioStation.position)).where(RadioStation.connection_id == conn.id)
    )
    station = RadioStation(
        connection_id=conn.id,
        name=body.name,
        picture=body.picture,
        picture_preset=body.picture_preset,
        picture_colours=body.picture_colours,
        spec=_spec(body),
        rules=body.rules.model_dump(),
        position=(last or 0) + 1,
    )
    db.add(station)
    await db.commit()
    return _out(station)


@router.put("/stations/{station_id}", response_model=RadioStationOut)
async def update_station(
    library_id: int, station_id: int, body: RadioStationIn, db: DbDep, user: UserDep
) -> RadioStationOut:
    conn = await get_connection(db, user, library_id)
    station = await _station(db, conn, station_id)
    station.name = body.name
    station.picture = body.picture
    station.picture_preset = body.picture_preset
    station.picture_colours = body.picture_colours
    station.spec = _spec(body)
    station.rules = body.rules.model_dump()
    await db.commit()
    return _out(station)


@router.get(
    "/stations/{station_id}/picture",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def station_picture(
    library_id: int,
    station_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    size: Annotated[int, Query(ge=120, le=1000)] = 300,
) -> RawResponse:
    """A station's picture: its name in its playlist image look, in its own colours if it has
    them (drawn once, then kept)."""
    conn = await get_connection(db, user, library_id)
    station = await _station(db, conn, station_id)
    preset = (
        await db.get(PlaylistArtPreset, station.picture_preset) if station.picture_preset else None
    )
    if preset is None or preset.library_id != conn.library_id:
        preset = await images.default_preset(db, conn.library_id)
    style = ArtStyle.model_validate(preset.style)
    if station.picture_colours:
        style = style.model_copy(update={"colors": station.picture_colours})
    key = hashlib.sha256(
        json.dumps([style.model_dump(mode="json"), station.name, station.picture, size]).encode()
    ).hexdigest()[:32]
    folder = settings.data_dir / "station-images"
    path = folder / f"{key}.jpg"
    headers = {"Cache-Control": "private, max-age=86400"}
    if path.exists():
        return RawResponse(path.read_bytes(), media_type="image/jpeg", headers=headers)
    covers: list[bytes] = []
    photo: bytes | None = None
    if style.background == "covers":
        covers = await sample_covers(
            db, connection_client(conn, cipher, settings, http), conn.library_id
        )
    elif style.background == "artist":
        mbid = await artist_mbid(db, conn.library_id, None)
        urls = await images.artist_photos(db, http, settings, mbid) if mbid else []
        url = images.pick(urls, station.picture)
        photo = await images.picture(http, url) if url else None
    try:
        jpeg, _ = await images.make(
            http,
            settings,
            style,
            station.name,
            seed=station.picture,
            side=size,
            pictures=images.Pictures(covers=covers, photo=photo),
        )
    except images.IMAGE_ERRORS as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture") from exc
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jpeg)
    return RawResponse(jpeg, media_type="image/jpeg", headers=headers)


@router.delete("/stations/{station_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_station(library_id: int, station_id: int, db: DbDep, user: UserDep) -> Response:
    conn = await get_connection(db, user, library_id)
    await db.delete(await _station(db, conn, station_id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/next", response_model=RadioNextOut)
async def next_songs(
    library_id: int,
    body: RadioNextIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    background: BackgroundTasks,
) -> RadioNextOut:
    """The next songs for a station (sent as it is, so a draft or changed dials play too),
    going on from what it has played."""
    conn = await get_connection(db, user, library_id)
    _warm(background, user, conn)
    client = connection_client(conn, cipher, settings, http)
    songs = await radio.next_songs(
        db,
        client,
        conn,
        user.id,
        body.station,
        body.history,
        body.count,
        body.elapsed_s,
        bridge=_bridge(user),
        own=_own(user, db, settings.data_dir, conn),
    )
    return RadioNextOut(songs=songs)


@router.post("/dj", response_model=RadioNextOut)
async def dj_songs(
    library_id: int,
    body: GuestDjIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> RadioNextOut:
    """A DJ on what's playing (an album, a playlist, tracks): its tracks to go right after the
    one that just started (none when it has nothing to add there)."""
    conn = await get_connection(db, user, library_id)
    client = connection_client(conn, cipher, settings, http)
    answer = await guest_dj.guest_songs(
        db,
        client,
        conn,
        user.id,
        body.dj,
        body.after,
        body.next,
        body.avoid,
        bridge=_bridge(user),
        own=_own(user, db, settings.data_dir, conn),
    )
    return RadioNextOut(songs=answer.songs, close=answer.close)


def _warm(background: BackgroundTasks, user: User, conn: LibraryConnection) -> None:
    """The library's songs made ready (or fresh again) for stations, after the response."""
    background.add_task(
        radio.warm, user.id, conn.id, conn.library_id, list(conn.music_section_keys)
    )


def _bridge(user: User) -> tuple[int, int]:
    """The fewest and most tracks the person has the bridge put in (Settings → Play)."""
    prefs = PlayerSettings.model_validate((user.preferences or {}).get("player") or {})
    return prefs.bridge_min, prefs.bridge_max


def _own(user: User, db: AsyncSession, data_dir: Path, conn: LibraryConnection) -> OwnEars:
    """Our own analysis for the DJs, answering with what the person can see."""
    return OwnEars(db, data_dir, conn.library_id, user.id)
