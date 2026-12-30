"""Smart playlists: the builder's helpers, a live preview, and saved playlists."""

from __future__ import annotations

import asyncio
import random
import re
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select

from humpback import music_folders, tidal
from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection, writing_client
from humpback.api.routes.library.parts import credited
from humpback.api.schemas import (
    MusicFolderPick,
    OtherPlaylistOut,
    PlaylistAddIn,
    PlaylistDetail,
    PlaylistImportIn,
    PlaylistImportMatch,
    PlaylistImportOut,
    PlaylistImportPreviewOut,
    PlaylistImportSong,
    PlaylistIn,
    PlaylistOut,
    PlaylistPreviewOut,
    PlaylistSearchOut,
    PlaylistSong,
    PlaylistSongsOut,
    PlaylistSuggestionsOut,
    PlaylistTracksIn,
    SeedArtist,
    SeedTrack,
    SpotifyImportIn,
)
from humpback.config import Settings
from humpback.db.instance import get_spotify_app, get_tidal_client
from humpback.db.models import Album, Artist, LibraryConnection, Playlist, SonicNeighbour, Track
from humpback.errors import LibraryError
from humpback.library.queries import visible
from humpback.library_client import LibraryClient
from humpback.player.own_ears import OwnEars
from humpback.playlists import builder, images, imports, spotify
from humpback.playlists.definition import Definition
from humpback.playlists.service import (
    BATCH,
    PlaylistError,
    _client,
    m3u,
    remove_from_library,
    select_songs,
    summarise,
    utcnow,
)
from humpback.playlists.service import (
    build as build_playlist,
)
from humpback.plex.server import READ_ONLY
from humpback.worker import ACTIVE, enqueue_playlist_build

router = APIRouter(prefix="/api/libraries/{library_id}/playlists", tags=["playlists"])

# The most songs a playlist always has (Definition.tracks).
MAX_ALWAYS = 2000

PREVIEW_SONGS = 100
# Seeds asked for sonically similar items (each is one request to Plex).
SONIC_SEEDS = 3
KeyList = Annotated[list[int], Query(max_length=200)]


def _artist(r: Any) -> SeedArtist:
    return SeedArtist(item_key=r.item_key, title=r.title, thumb=r.thumb)


def _track(r: Any) -> SeedTrack:
    return SeedTrack(
        item_key=r.item_key,
        title=r.title,
        artist=r.artist,
        thumb=r.thumb,
        duration_ms=getattr(r, "duration_ms", None),
    )


def _scope(conn: LibraryConnection) -> dict[str, Any]:
    return {
        "user_id": conn.user_id,
        "library_id": conn.library_id,
        "sections": list(conn.music_section_keys),
    }


# What else a playlist can be made from than tracks chosen one by one.
_RULED = (
    "artists",
    "forgotten",
    "long_unheard",
    "new_albums",
    "title_words",
    "all_covers",
    "sound",
    "whole_library",
)


def by_hand(p: Playlist) -> bool:
    """Whether it's a playlist made by hand: just the tracks chosen, in their order (not one
    made from rules, and not a gig's, which is kept in step with its setlists)."""
    d = p.definition or {}
    return (
        d.get("order") == "listed"
        and bool(d.get("tracks"))
        and not any(d.get(name) for name in _RULED)
        and p.schedule == "manual"
        and "setlist" not in (p.display or {})
    )


def _out(p: Playlist) -> PlaylistOut:
    return PlaylistOut(
        **{
            name: getattr(p, name)
            for name in PlaylistOut.model_fields
            if name not in ("exportable", "by_hand")
        },
        exportable=bool(p.song_keys),
        by_hand=by_hand(p),
    )


async def _get(db: DbDep, conn: LibraryConnection, playlist_id: int) -> Playlist:
    playlist = await db.scalar(
        select(Playlist).where(Playlist.id == playlist_id, Playlist.connection_id == conn.id)
    )
    if playlist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Playlist not found")
    return playlist


# --- builder helpers -----------------------------------------------------------------------


@router.get("/search", response_model=PlaylistSearchOut)
async def search(
    library_id: int,
    db: DbDep,
    user: UserDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
) -> PlaylistSearchOut:
    conn = await get_connection(db, user, library_id)
    artists, tracks = await builder.search(db, q=q.strip(), **_scope(conn))
    return PlaylistSearchOut(
        artists=[_artist(a) for a in artists], tracks=[_track(t) for t in tracks]
    )


@router.get("/tag-artists", response_model=list[SeedArtist])
async def tag_artists(library_id: int, tag_id: int, db: DbDep, user: UserDep) -> list[SeedArtist]:
    """A genre's or mood's top 10 artists, to start a playlist from."""
    conn = await get_connection(db, user, library_id)
    rows = await builder.top_artists_for_tag(db, tag_id=tag_id, **_scope(conn))
    return [_artist(r) for r in rows]


@router.get("/folders", response_model=list[MusicFolderPick])
async def folders(library_id: int, db: DbDep, user: UserDep) -> list[MusicFolderPick]:
    """The library's music folders, to leave one out (a Plex server's one folder: none)."""
    conn = await get_connection(db, user, library_id)
    return [
        MusicFolderPick(id=f.id, name=f.name) for f in await music_folders.of(db, conn.library_id)
    ]


@router.get("/suggestions", response_model=PlaylistSuggestionsOut)
async def suggestions(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    artists: KeyList = [],  # noqa: B006 - FastAPI query default
    tracks: KeyList = [],  # noqa: B006
) -> PlaylistSuggestionsOut:
    """Artists similar to the chosen ones, and sonically similar artists and songs."""
    conn = await get_connection(db, user, library_id)
    scope = _scope(conn)
    similar = await builder.similar_artists(db, artists=artists, **scope)

    # What sounds like them, by our own analysis: the artists' neighbours (as an artist's
    # page has them), and the tracks nearest each track.
    chosen = set(artists) | set(tracks) | {a.item_key for a in similar}
    sonic_artist_keys: list[int] = []
    if artists[:SONIC_SEEDS]:
        near = await db.scalars(
            select(SonicNeighbour.neighbour_item_key)
            .where(
                SonicNeighbour.library_id == conn.library_id,
                SonicNeighbour.artist_item_key.in_(artists[:SONIC_SEEDS]),
            )
            .order_by(SonicNeighbour.rank.nulls_last(), SonicNeighbour.neighbour_item_key)
        )
        sonic_artist_keys = [k for k in dict.fromkeys(near) if k not in chosen]
    ears = OwnEars(db, settings.data_dir, conn.library_id, user.id)
    sonic_track_keys: list[int] = []
    for key in tracks[:SONIC_SEEDS]:
        for other in (await ears.nearest(key))[:20]:
            if other not in chosen and other not in sonic_track_keys:
                sonic_track_keys.append(other)
    sonic_a, sonic_t = await builder.visible_items(
        db, artist_keys=sonic_artist_keys, track_keys=sonic_track_keys, **scope
    )
    order_a = {k: i for i, k in enumerate(sonic_artist_keys)}
    order_t = {k: i for i, k in enumerate(sonic_track_keys)}
    return PlaylistSuggestionsOut(
        similar=[_artist(a) for a in similar],
        sonic_artists=[_artist(a) for a in sorted(sonic_a, key=lambda r: order_a[r.item_key])][:20],
        sonic_tracks=[_track(t) for t in sorted(sonic_t, key=lambda r: order_t[r.item_key])][:20],
    )


@router.post(
    "/preview",
    response_model=PlaylistPreviewOut,
    dependencies=[rate_limit("playlist-preview", limit=120, window=60)],
)
async def preview(
    library_id: int, definition: Definition, db: DbDep, user: UserDep
) -> PlaylistPreviewOut:
    conn = await get_connection(db, user, library_id)
    songs, matched = await select_songs(db, conn, definition, random.Random())  # noqa: S311
    summary = summarise(songs)
    by = await credited(
        db, user.id, conn, {(s.artist, s.artist_key) for s in songs[:PREVIEW_SONGS]}
    )
    return PlaylistPreviewOut(
        matched=matched,
        count=summary["count"],
        duration_ms=summary["duration_ms"],
        artists=summary["artists"],
        top_artists=summary["top_artists"],
        songs=[
            PlaylistSong(
                item_key=s.item_key,
                title=s.title,
                artist=s.artist,
                artist_parts=by.get((s.artist, s.artist_key), []),
                artist_key=s.artist_key,
                album=s.album,
                thumb=s.thumb,
                duration_ms=s.duration_ms,
                rating=s.rating,
            )
            for s in songs[:PREVIEW_SONGS]
        ],
    )


# --- saved playlists -----------------------------------------------------------------------


@router.get("", response_model=list[PlaylistOut])
async def list_playlists(library_id: int, db: DbDep, user: UserDep) -> list[PlaylistOut]:
    conn = await get_connection(db, user, library_id)
    rows = await db.scalars(
        select(Playlist).where(Playlist.connection_id == conn.id).order_by(Playlist.name)
    )
    return [_out(p) for p in rows]


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except TypeError, ValueError:
        return None


@router.get("/other", response_model=list[OtherPlaylistOut])
async def plex_playlists(
    library_id: int, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> list[OtherPlaylistOut]:
    """Your playlists that aren't built by Humpback (those are in the list above): made by
    hand, brought over, or imported from a file or a link."""
    conn = await get_connection(db, user, library_id)
    ours = set(
        await db.scalars(
            select(Playlist.playlist_key).where(
                Playlist.connection_id == conn.id, Playlist.playlist_key.is_not(None)
            )
        )
    )
    try:
        found = await _client(settings, http, conn).audio_playlists()
    except PlaylistError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except (LibraryError, httpx.HTTPError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The playlists couldn't be read.") from exc
    out = []
    for p in found:
        key = _int(p.get("ratingKey"))
        if key is None or key in ours or not p.get("title"):
            continue
        out.append(
            OtherPlaylistOut(
                key=key,
                title=str(p["title"]),
                summary=p.get("summary") or None,
                smart=bool(p.get("smart")),
                tracks=_int(p.get("leafCount")) or 0,
                duration_ms=_int(p.get("duration")),
                picture=p.get("thumb") or p.get("composite") or None,
            )
        )
    return sorted(out, key=lambda x: x.title.casefold())


@router.post("/other/{key}/adopt", response_model=PlaylistOut, status_code=status.HTTP_201_CREATED)
async def adopt_playlist(
    library_id: int, key: int, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> PlaylistOut:
    """Make one of your ordinary playlists one Humpback builds: the same playlist (nothing
    is copied), its tracks kept in their order, to edit like any other."""
    conn = await get_connection(db, user, library_id)
    if await db.scalar(
        select(Playlist.id).where(Playlist.connection_id == conn.id, Playlist.playlist_key == key)
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "That playlist is in Humpback already.")
    try:
        client = _client(settings, http, conn)
        found = next(
            (p for p in await client.audio_playlists() if _int(p.get("ratingKey")) == key), None
        )
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Playlist not found")
        if found.get("smart"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "A smart playlist keeps itself up to date: play it as it is.",
            )
        keys = list(dict.fromkeys(await client.playlist_item_keys(key)))
    except PlaylistError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except (LibraryError, httpx.HTTPError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The playlists couldn't be read.") from exc
    if not keys:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That playlist is empty.")
    if len(keys) > MAX_ALWAYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"That playlist is too long to bring in (at most {MAX_ALWAYS:,} tracks).",
        )
    definition = Definition(tracks=keys, order="listed", limit=None)
    songs, matched = await select_songs(db, conn, definition, random.Random())  # noqa: S311
    playlist = Playlist(
        connection_id=conn.id,
        name=str(found["title"])[:200],
        description=(found.get("summary") or "").strip() or None,
        definition=definition.model_dump(),
        display={},
        schedule="manual",
        playlist_key=key,
        status="ok",
        last_result={**summarise(songs), "matched": matched},
        song_keys=[s.item_key for s in songs],
        last_built_at=utcnow(),
        art={"kind": "none"},
    )
    db.add(playlist)
    await db.commit()
    await db.refresh(playlist)
    return _out(playlist)


@router.get(
    "/{playlist_id}/image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def playlist_image(
    library_id: int, playlist_id: int, db: DbDep, user: UserDep, settings: SettingsDep
) -> Response:
    """The image last made for the playlist (by Humpback)."""
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    try:
        body = await asyncio.to_thread(images.built_path(settings, playlist.id).read_bytes)
    except OSError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No image yet") from exc
    return Response(
        body, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"}
    )


@router.get("/{playlist_id}/songs", response_model=PlaylistSongsOut)
async def playlist_songs(
    library_id: int, playlist_id: int, db: DbDep, user: UserDep
) -> PlaylistSongsOut:
    """The songs of the last build, in the playlist's order (only those the person can see)."""
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    keys = [int(k) for k in playlist.song_keys or []]
    if not keys:
        return PlaylistSongsOut(songs=[], built=playlist.last_built_at is not None)
    state, cond, where = visible(Track, user.id, conn)
    rows = await db.execute(
        select(
            Track,
            func.coalesce(Track.original_title, Artist.title),
            Album.title,
            Album.thumb,
            state.user_rating,
        )
        .join(state, cond)
        .outerjoin(
            Artist,
            (Artist.library_id == Track.library_id) & (Artist.item_key == Track.artist_item_key),
        )
        .outerjoin(
            Album,
            (Album.library_id == Track.library_id) & (Album.item_key == Track.album_item_key),
        )
        .where(*where, Track.item_key.in_(keys))
    )
    found = {
        t.item_key: PlaylistSong(
            item_key=t.item_key,
            title=t.title,
            artist=artist,
            artist_key=t.artist_item_key,
            album=album,
            album_key=t.album_item_key,
            thumb=thumb,
            duration_ms=t.duration_ms,
            rating=rating,
        )
        for t, artist, album, thumb, rating in rows
    }
    by = await credited(db, user.id, conn, {(s.artist, s.artist_key) for s in found.values()})
    for song in found.values():
        song.artist_parts = by.get((song.artist, song.artist_key), [])
    return PlaylistSongsOut(songs=[found[k] for k in keys if k in found], built=True)


@router.get("/{playlist_id}", response_model=PlaylistDetail)
async def get_playlist(
    library_id: int, playlist_id: int, db: DbDep, user: UserDep
) -> PlaylistDetail:
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    definition = playlist.definition or {}
    artist_keys = [int(k) for k in definition.get("artists", [])]
    track_keys = [int(k) for k in definition.get("tracks", [])]
    artists, tracks = await builder.visible_items(
        db, artist_keys=artist_keys, track_keys=track_keys, **_scope(conn)
    )
    order_a = {k: i for i, k in enumerate(artist_keys)}
    order_t = {k: i for i, k in enumerate(track_keys)}
    return PlaylistDetail(
        **_out(playlist).model_dump(),
        seed_artists=[_artist(a) for a in sorted(artists, key=lambda r: order_a[r.item_key])],
        seed_tracks=[_track(t) for t in sorted(tracks, key=lambda r: order_t[r.item_key])],
    )


async def _save_and_build(db: DbDep, playlist: Playlist) -> PlaylistOut:
    playlist.status = "queued"
    playlist.error = None
    await db.commit()
    await db.refresh(playlist)
    await enqueue_playlist_build(playlist)
    return _out(playlist)


def _apply(playlist: Playlist, body: PlaylistIn) -> None:
    playlist.name = body.name.strip()
    playlist.description = (body.description or "").strip() or None
    playlist.definition = body.definition.model_dump()
    playlist.display = body.display
    if playlist.schedule != body.schedule:
        playlist.next_run_at = None
    playlist.schedule = body.schedule
    # What's in Plex stays known, so an unchanged image isn't uploaded again.
    applied = (playlist.art or {}).get("applied")
    playlist.art = {**body.art.model_dump(exclude={"applied"}), "applied": applied}


@router.post("", response_model=PlaylistOut, status_code=status.HTTP_201_CREATED)
async def create_playlist(
    library_id: int, body: PlaylistIn, db: DbDep, user: UserDep
) -> PlaylistOut:
    """Save a playlist and build it (in the background)."""
    conn = await get_connection(db, user, library_id)
    playlist = Playlist(connection_id=conn.id)
    _apply(playlist, body)
    db.add(playlist)
    return await _save_and_build(db, playlist)


@router.put("/{playlist_id}", response_model=PlaylistOut)
async def update_playlist(
    library_id: int, playlist_id: int, body: PlaylistIn, db: DbDep, user: UserDep
) -> PlaylistOut:
    """Change a playlist and rebuild it (its tracks are replaced in place)."""
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    if playlist.status == "running":
        raise HTTPException(status.HTTP_409_CONFLICT, "This playlist is being built; try again.")
    _apply(playlist, body)
    return await _save_and_build(db, playlist)


@router.post("/{playlist_id}/songs", response_model=PlaylistOut)
async def add_songs(
    library_id: int,
    playlist_id: int,
    body: PlaylistAddIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> PlaylistOut:
    """Add songs to a playlist (the menu's "Add to a playlist"): they go on the end of it in
    Plex now (nothing's rebuilt, so its order stays), and among the songs it always has, so
    a refresh keeps them. Songs it already has, or that you can't see, are left out."""
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    if playlist.status == "running":
        raise HTTPException(status.HTTP_409_CONFLICT, "This playlist is being built; try again.")
    state, cond, where = visible(Track, user.id, conn)
    seen = set(
        await db.scalars(
            select(Track.item_key)
            .join(state, cond)
            .where(*where, Track.item_key.in_(body.item_keys))
        )
    )
    if not seen:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    definition = Definition.model_validate(playlist.definition)
    new = [k for k in dict.fromkeys(body.item_keys) if k in seen and k not in definition.tracks]
    if len(definition.tracks) + len(new) > MAX_ALWAYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"A playlist can always have at most {MAX_ALWAYS:,} tracks.",
        )
    if not new:
        return _out(playlist)
    definition.tracks = [*definition.tracks, *new]
    playlist.definition = definition.model_dump()
    if by_hand(playlist):
        # Made by hand: its tracks are the ones chosen, so it's simply written again.
        return await _write_now(db, http, settings, playlist)
    if playlist.playlist_key is None:
        # Not in Plex yet: build it (with them).
        return await _save_and_build(db, playlist)
    client = writing_client(conn, cipher, settings, http)
    try:
        # (Only those it hasn't got: one may be in it already, by its rules.)
        there = set(await client.playlist_item_keys(playlist.playlist_key))
        if missing := [k for k in new if k not in there]:
            await client.add_to_playlist(
                playlist.playlist_key, conn.server.machine_identifier, missing
            )
    except (LibraryError, httpx.HTTPError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"They couldn't be added: {exc}") from exc
    await db.commit()
    await db.refresh(playlist)
    return _out(playlist)


async def _write_now(
    db: DbDep, http: httpx.AsyncClient, settings: Settings, playlist: Playlist
) -> PlaylistOut:
    """Write a playlist made by hand again, here and now (nothing's picked, so it's quick)."""
    await db.commit()
    await build_playlist(db, http, settings, playlist.id)
    await db.refresh(playlist)
    return _out(playlist)


@router.put("/{playlist_id}/songs", response_model=PlaylistOut)
async def set_songs(
    library_id: int,
    playlist_id: int,
    body: PlaylistTracksIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> PlaylistOut:
    """The tracks of a playlist made by hand, in their new order: how one is taken out or
    moved. (A playlist made from rules is changed by its rules.)"""
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    if playlist.status in ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "This playlist is being built; try again.")
    if not by_hand(playlist):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This playlist is made from its rules: change those instead.",
        )
    wanted = list(dict.fromkeys(body.item_keys))
    state, cond, where = visible(Track, user.id, conn)
    seen = set(
        await db.scalars(
            select(Track.item_key).join(state, cond).where(*where, Track.item_key.in_(wanted))
        )
    )
    keys = [k for k in wanted if k in seen]
    if not keys:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    definition = Definition.model_validate(playlist.definition)
    definition.tracks = keys
    playlist.definition = definition.model_dump()
    return await _write_now(db, http, settings, playlist)


@router.post("/{playlist_id}/build", response_model=PlaylistOut)
async def rebuild_playlist(
    library_id: int, playlist_id: int, db: DbDep, user: UserDep
) -> PlaylistOut:
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    if playlist.status in ACTIVE:
        return _out(playlist)
    return await _save_and_build(db, playlist)


@router.get(
    "/{playlist_id}/export.m3u8",
    response_class=PlainTextResponse,
    responses={200: {"content": {"audio/x-mpegurl": {}}}},
)
async def export_m3u(
    library_id: int,
    playlist_id: int,
    db: DbDep,
    user: UserDep,
    paths: Annotated[Literal["library", "relative"], Query()] = "library",
) -> PlainTextResponse:
    """The songs of the last build as an M3U8 (UTF-8) file, for other players. Paths are as Plex
    sees them, or relative to the music library's root folder."""
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    if not playlist.song_keys:
        raise HTTPException(status.HTTP_409_CONFLICT, "Build the playlist first.")
    body = await m3u(db, conn, playlist, relative=paths == "relative")
    name = re.sub(r"[^A-Za-z0-9 ._-]+", "", playlist.name).strip() or "playlist"
    return PlainTextResponse(
        body,
        media_type="audio/x-mpegurl",
        headers={"Content-Disposition": f'attachment; filename="{name}.m3u8"'},
    )


@router.delete("/{playlist_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_playlist(
    library_id: int,
    playlist_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    built_too: bool = True,
) -> Response:
    """Delete the playlist's rules, and (by default) the playlist they built too."""
    conn = await get_connection(db, user, library_id)
    playlist = await _get(db, conn, playlist_id)
    if built_too:
        try:
            await remove_from_library(db, http, settings, playlist)
        except PlaylistError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await db.delete(playlist)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- importing playlists from elsewhere (files) ---------------------------------------------

MAX_FILE = 5 * 1024 * 1024


@router.post(
    "/import/preview",
    response_model=PlaylistImportPreviewOut,
    dependencies=[rate_limit("playlist-import", 30, 60)],
    openapi_extra={
        "requestBody": {"content": {"application/octet-stream": {"schema": {"type": "string"}}}}
    },
)
async def preview_import(
    library_id: int,
    request: Request,
    db: DbDep,
    user: UserDep,
    filename: Annotated[str, Query(max_length=300)] = "playlist",
) -> PlaylistImportPreviewOut:
    """Read a playlist file (CSV such as Exportify's, M3U, JSPF) and match its songs to the
    library on this server. Nothing is made until it's confirmed."""
    conn = await get_connection(db, user, library_id)
    body = await request.body()
    if len(body) > MAX_FILE:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Files can be up to 5 MB.")
    try:
        name, entries = imports.parse(filename, body.decode("utf-8-sig", errors="replace"))
    except imports.PlaylistFileError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return await _preview(db, user.id, conn, name, entries)


async def _preview(
    db: DbDep, user_id: int, conn: LibraryConnection, name: str | None, entries: list[imports.Entry]
) -> PlaylistImportPreviewOut:
    matches = await imports.match(db, user_id, conn, entries)
    songs = [
        PlaylistImportSong(
            index=i,
            title=e.title,
            artist=e.artists[0] if e.artists else "",
            album=e.album,
            duration_ms=e.duration_ms,
            match=PlaylistImportMatch.model_validate(m, from_attributes=True) if m else None,
        )
        for i, (e, m) in enumerate(zip(entries, matches, strict=True))
    ]
    return PlaylistImportPreviewOut(
        name=name, total=len(songs), matched=sum(1 for s in songs if s.match), songs=songs
    )


@router.post(
    "/import/spotify",
    response_model=PlaylistImportPreviewOut,
    dependencies=[rate_limit("playlist-import", 30, 60)],
)
async def preview_spotify(
    library_id: int,
    body: SpotifyImportIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> PlaylistImportPreviewOut:
    """Read a public Spotify playlist (its link) and match its songs, like a file."""
    conn = await get_connection(db, user, library_id)
    app = await get_spotify_app(db, settings)
    if app is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Spotify isn't set up: an admin can add a Spotify app in Settings → Services.",
        )
    try:
        pid = spotify.playlist_id(body.url)
        token = await spotify.access_token(http, app[0], app[1], settings.spotify_accounts_url)
        name, entries = await spotify.read_playlist(http, token, pid, settings.spotify_api_url)
    except spotify.SpotifyError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if not entries:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That playlist has no tracks.")
    return await _preview(db, user.id, conn, name, entries)


@router.post(
    "/import/tidal",
    response_model=PlaylistImportPreviewOut,
    dependencies=[rate_limit("playlist-import", 30, 60)],
)
async def preview_tidal(
    library_id: int,
    body: SpotifyImportIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> PlaylistImportPreviewOut:
    """Read a public Tidal playlist (its link) and match its songs, like a file."""
    conn = await get_connection(db, user, library_id)
    client = await get_tidal_client(db, settings)
    if client is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Tidal isn't set up: an admin can add a Tidal app in Settings → Services.",
        )
    try:
        name, songs = await tidal.read_playlist(http, settings, client, body.url, imports.MAX_SONGS)
    except tidal.TidalError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if not songs:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That playlist has no tracks.")
    return await _preview(db, user.id, conn, name, [imports.Entry(*song) for song in songs])


@router.post(
    "/import",
    response_model=PlaylistImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("playlist-import", 30, 60)],
)
async def create_import(
    library_id: int,
    body: PlaylistImportIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> PlaylistImportOut:
    """Make the imported playlist (the person's own), tracks in order."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn)
    allowed = set(
        await db.scalars(
            select(Track.item_key)
            .join(state, cond)
            .where(*where, Track.item_key.in_(body.item_keys))
        )
    )
    keys = [k for k in body.item_keys if k in allowed]
    if not keys:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "None of those tracks are in the library."
        )
    try:
        client = _client(settings, http, conn)
        if not isinstance(client, LibraryClient):
            raise HTTPException(status.HTTP_409_CONFLICT, READ_ONLY)
        batches = [keys[i : i + BATCH] for i in range(0, len(keys), BATCH)]
        key = await client.create_playlist(
            body.name.strip(), conn.server.machine_identifier, batches[0]
        )
        for batch in batches[1:]:
            await client.add_to_playlist(key, conn.server.machine_identifier, batch)
    except PlaylistError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except LibraryError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"Plex didn't make the playlist: {exc}"
        ) from exc
    return PlaylistImportOut(playlist_key=key, songs=len(keys))
