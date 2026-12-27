"""Public links (humpback.sharing): the admin's settings, making, listing and revoking links
(to an album, a song, a mix tape, a CD or the soniverse), and the routes a link's page uses
without logging in (the only ones that work without)."""

from __future__ import annotations

import asyncio
import base64
import binascii
import datetime as dt
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.responses import Response as RawResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from humpback import sharing
from humpback.api.deps import (
    AdminDep,
    CipherDep,
    DbDep,
    HttpDep,
    SettingsDep,
    StreamHttpDep,
    UserDep,
)
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import connection_client, get_connection, playing_client
from humpback.api.routes.player import stream_converted, stream_file
from humpback.api.routes.previews import visible_track
from humpback.api.routes.soniverse import soniverse_of
from humpback.api.schemas import (
    ListenedIn,
    MixLook,
    PublicShareOut,
    PublicTrack,
    ShareCountry,
    ShareHereOut,
    ShareLinkIn,
    ShareLinkOut,
    SharingAddress,
    SharingOut,
    SoniverseArtistOut,
    SoniverseOut,
    SoniverseShareOptions,
)
from humpback.artwork.images import ImageError, open_image, to_jpeg
from humpback.artwork.text import FontError, font_path
from humpback.config import Settings
from humpback.db import get_sessionmaker, release
from humpback.db.instance import get_fonts
from humpback.db.models import (
    Album,
    Artist,
    Library,
    LibraryConnection,
    Playlist,
    ShareLink,
    ShareVisitor,
    Track,
    User,
)
from humpback.errors import LibraryError
from humpback.library.queries import visible
from humpback.player import transcode
from humpback.security.crypto import DecryptionError, TokenCipher
from humpback.server_stats.playing import metered

router = APIRouter(prefix="/api", tags=["sharing"])
public_router = APIRouter(
    prefix="/api/s",
    tags=["sharing"],
    dependencies=[rate_limit("share-public", limit=600, window=60)],
)

PUBLIC = {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "private, no-store"}


def _out(settings: Settings, s: sharing.SharingSettings) -> SharingOut:
    links = sharing.link_addresses(settings)
    return SharingOut(
        enabled=s.enabled and bool(links),
        broadcasts=s.broadcasts and bool(links),
        can_enable=bool(links),
        addresses=[
            SharingAddress(url=url, source=src, https=url.startswith("https://"))
            for url, src in sharing.addresses(settings)
        ],
        address=s.address if s.address in links else (links[0] if links else None),
        expiry=s.expiry,
        bandwidth_mb=s.bandwidth_mb,
        quality=s.quality,
    )


@router.get("/sharing", response_model=SharingOut)
async def get_sharing(db: DbDep, _: UserDep, settings: SettingsDep) -> SharingOut:
    return _out(settings, await sharing.get_settings(db))


@router.put("/admin/sharing", response_model=SharingOut)
async def put_sharing(
    body: sharing.SharingSettings, db: DbDep, _: AdminDep, settings: SettingsDep
) -> SharingOut:
    if (body.enabled or body.broadcasts) and not sharing.link_addresses(settings):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Public links need one of the app's addresses to be https.",
        )
    await sharing.set_settings(db, body)
    await db.commit()
    return _out(settings, body)


def _share_out(
    link: ShareLink, by: str, cipher: TokenCipher, countries: list[ShareCountry] | None = None
) -> ShareLinkOut:
    countries = countries or []
    try:
        token = sharing.open_token(cipher, link.token_enc)
    except DecryptionError:  # (sealed with another APP_SECRET_KEY: listed without its address)
        token = ""
    return ShareLinkOut(
        opens=link.opens,
        last_opened_at=link.last_opened_at,
        listened_s=link.listened_s,
        bytes_sent=link.bytes_sent,
        visitors=sum(c.visitors for c in countries),
        countries=countries,
        id=link.id,
        token=token,
        kind=link.kind,
        item_key=link.item_key,
        title=link.title,
        subtitle=link.subtitle,
        created_at=link.created_at,
        expires_at=link.expires_at,
        revoked_at=link.revoked_at,
        plays=link.plays,
        by=by,
        soniverse=_options(link),
    )


def _options(link: ShareLink) -> SoniverseShareOptions | None:
    """What a soniverse's link shows (None: it's another kind of link)."""
    if link.kind != "soniverse":
        return None
    return SoniverseShareOptions.model_validate(link.look or {})


@router.post(
    "/libraries/{library_id}/shares",
    response_model=ShareLinkOut,
    status_code=status.HTTP_201_CREATED,
)
async def make_share(
    library_id: int,
    body: ShareLinkIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    cipher: CipherDep,
) -> ShareLinkOut:
    """A public link to an album, a song, a mix or the soniverse of the user's."""
    if not _out(settings, await sharing.get_settings(db)).enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Public links are off")
    conn = await get_connection(db, user, library_id)
    if body.kind == "soniverse":
        if await db.scalar(select(Library.kind).where(Library.id == conn.library_id)) != "own":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Only Humpback's own libraries have one"
            )
        token = sharing.new_token()
        link = ShareLink(
            token_hash=sharing.token_hash(token),
            token_enc=sharing.seal_token(cipher, token),
            user_id=user.id,
            connection_id=conn.id,
            kind="soniverse",
            item_key=conn.library_id,
            title="Soniverse",
            subtitle=None,
            expires_at=sharing.expires_at(body.expiry),
            look=(body.soniverse or SoniverseShareOptions()).model_dump(),
        )
        db.add(link)
        await db.commit()
        return _share_out(link, user.username, cipher)
    songs: list[int] | None = None
    picture: bytes | None = None
    if body.kind in ("tape", "cd"):
        if body.look is None or not body.songs:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "A mix needs tracks and a look"
            )
        if body.item_key:  # (made from a playlist; 0: from scratch)
            playlist = await db.get(Playlist, body.item_key)
            if playlist is None or playlist.connection_id != conn.id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Playlist not found")
        songs = await mix_songs(db, user, conn, body.kind, body.songs, body.look.side_a)
        picture = await mix_picture(body.picture) if body.picture else None
        title, subtitle = body.look.title, body.look.note or None
    else:
        link = await link_to(
            db, user, conn, body.kind, body.item_key, sharing.expires_at(body.expiry), cipher
        )
        await db.commit()
        return _share_out(link, user.username, cipher)
    token = sharing.new_token()
    link = ShareLink(
        token_hash=sharing.token_hash(token),
        token_enc=sharing.seal_token(cipher, token),
        user_id=user.id,
        connection_id=conn.id,
        kind=body.kind,
        item_key=body.item_key,
        title=title,
        subtitle=subtitle,
        expires_at=sharing.expires_at(body.expiry),
        songs=songs,
        look=body.look.model_dump() if songs and body.look else None,
        picture=picture,
    )
    db.add(link)
    await db.commit()
    return _share_out(link, user.username, cipher)


async def links_on(db: AsyncSession, settings: Settings) -> bool:
    """Public links are on (and the app has an https address for them)."""
    return _out(settings, await sharing.get_settings(db)).enabled


def link_address(db_settings: sharing.SharingSettings, settings: Settings, token: str) -> str:
    """A link's address, on the address chosen for links."""
    address = _out(settings, db_settings).address or ""
    return f"{address.rstrip('/')}/s/{token}"


async def link_to(
    db: AsyncSession,
    user: User,
    conn: LibraryConnection,
    kind: str,
    item_key: int,
    expires_at: dt.datetime | None,
    cipher: TokenCipher,
) -> ShareLink:
    """A new public link to an album or a track the person can see (added, not committed).
    404 when there's none such."""
    if kind == "album":
        state, cond, where = visible(Album, user.id, conn)
        album = await db.scalar(
            select(Album).join(state, cond).where(*where, Album.item_key == item_key)
        )
        if album is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
        title, subtitle = album.title, await _artist(db, conn.library_id, album.artist_item_key)
    else:
        track = await visible_track(db, user, conn, item_key)
        title = track.title
        subtitle = track.original_title or await _artist(db, conn.library_id, track.artist_item_key)
    token = sharing.new_token()
    link = ShareLink(
        token_hash=sharing.token_hash(token),
        token_enc=sharing.seal_token(cipher, token),
        user_id=user.id,
        connection_id=conn.id,
        kind="album" if kind == "album" else "song",
        item_key=item_key,
        title=title,
        subtitle=subtitle,
        expires_at=expires_at,
    )
    db.add(link)
    await db.flush()
    return link


async def mix_songs(
    db: AsyncSession,
    user: User,
    conn: LibraryConnection,
    kind: str,
    keys: list[int],
    side_a: int | None = None,
) -> list[int]:
    """A mix's songs, each one the maker can see, once, and all of them fitting on it."""
    if len(set(keys)) != len(keys):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A track is on it twice")
    state, cond, where = visible(Track, user.id, conn)
    found = dict(
        (
            await db.execute(
                select(Track.item_key, func.coalesce(Track.duration_ms, 0))
                .join(state, cond)
                .where(*where, Track.item_key.in_(keys))
            )
        ).all()
    )
    if len(found) != len(keys):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "A track wasn't found")
    if not sharing.mix_fits("cd" if kind == "cd" else "tape", [found[k] for k in keys], side_a):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Those don't fit on a CD (74 minutes)"
            if kind == "cd"
            else "Those don't fit on a tape (45 minutes a side)",
        )
    return keys


async def mix_picture(data_url: str) -> bytes:
    """A mix's picture (a playlist image's preview, as a data: URL): a square JPEG."""
    bad = HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That picture can't be read")
    head, _, data = data_url.partition(",")
    if not head.startswith("data:image/") or not head.endswith(";base64"):
        raise bad
    try:
        raw = base64.b64decode(data, validate=True)
    except binascii.Error as exc:
        raise bad from exc

    def square() -> bytes:
        from PIL import Image, ImageOps

        img = open_image(raw).convert("RGB")
        return to_jpeg(ImageOps.fit(img, (600, 600), Image.Resampling.LANCZOS), quality=88)

    try:
        return await asyncio.to_thread(square)
    except ImageError as exc:
        raise bad from exc


async def _artist(db: AsyncSession, library_id: int, key: int | None) -> str | None:
    if key is None:
        return None
    artist = await db.get(Artist, (library_id, key))
    return artist.title if artist else None


@router.get("/shares", response_model=list[ShareLinkOut])
async def list_shares(
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    everyone: Annotated[bool, Query(alias="all")] = False,
) -> list[ShareLinkOut]:
    """The links still working: the user's own, or (admins) everyone's."""
    now = dt.datetime.now(dt.UTC)
    query = (
        select(ShareLink, User.username)
        .join(User, User.id == ShareLink.user_id)
        .where(
            ShareLink.revoked_at.is_(None),
            (ShareLink.expires_at.is_(None)) | (ShareLink.expires_at > now),
        )
        .order_by(ShareLink.created_at.desc())
    )
    if not (everyone and user.is_admin):
        query = query.where(ShareLink.user_id == user.id)
    rows = (await db.execute(query)).all()
    # Where each was opened: people (addresses) by country, most first.
    countries: dict[int, list[ShareCountry]] = {}
    if rows:
        found = await db.execute(
            select(ShareVisitor.link_id, ShareVisitor.country_code, func.count())
            .where(ShareVisitor.link_id.in_([link.id for link, _ in rows]))
            .group_by(ShareVisitor.link_id, ShareVisitor.country_code)
            .order_by(func.count().desc(), ShareVisitor.country_code)
        )
        for link_id, code, n in found.all():
            countries.setdefault(link_id, []).append(ShareCountry(code=code, visitors=n))
    return [_share_out(link, by, cipher, countries.get(link.id)) for link, by in rows]


@router.patch("/shares/{share_id}", response_model=ShareLinkOut)
async def change_share(
    share_id: int, body: SoniverseShareOptions, db: DbDep, user: UserDep, cipher: CipherDep
) -> ShareLinkOut:
    """What a soniverse's link shows, changed (its maker's): the same link, at once."""
    link = await db.get(ShareLink, share_id)
    if link is None or link.user_id != user.id or link.revoked_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link")
    if link.kind != "soniverse":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only a soniverse's changes")
    link.look = body.model_dump()
    await db.commit()
    return _share_out(link, user.username, cipher)


@router.delete("/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_share(share_id: int, db: DbDep, user: UserDep) -> Response:
    """Revoke a link (its maker's, or anyone's for an admin): it stops working at once."""
    link = await db.get(ShareLink, share_id)
    if link is None or (link.user_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link")
    link.revoked_at = link.revoked_at or dt.datetime.now(dt.UTC)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/shares/here/{token}", response_model=ShareHereOut)
async def share_here(token: str, db: DbDep, user: UserDep, settings: SettingsDep) -> ShareHereOut:
    """What a public link shares, when it's in a library of the person's own here: an app
    opens its page there. 404 when it isn't (another server's link, a library that isn't
    theirs, a mix): the app shows what the link shows anyone. It doesn't count as opening it."""
    not_here = HTTPException(status.HTTP_404_NOT_FOUND, "Not in your library")
    link, made_on = await _live(db, settings, token)
    conn = await get_connection(db, user, made_on.library_id)
    if link.kind == "soniverse":
        return ShareHereOut(
            library_id=conn.library_id,
            kind="soniverse",
            item_key=conn.library_id,
            album_item_key=None,
        )
    if link.kind == "album":
        state, cond, where = visible(Album, user.id, conn)
        album = await db.scalar(
            select(Album.item_key).join(state, cond).where(*where, Album.item_key == link.item_key)
        )
        if album is None:
            raise not_here
        return ShareHereOut(
            library_id=conn.library_id, kind="album", item_key=album, album_item_key=album
        )
    if link.kind == "song":
        track = await visible_track(db, user, conn, link.item_key)
        return ShareHereOut(
            library_id=conn.library_id,
            kind="song",
            item_key=track.item_key,
            album_item_key=track.album_item_key,
        )
    raise not_here


# --- what a link's page uses (no login) -------------------------------------------------------


async def _live(
    db: AsyncSession, settings: Settings, token: str
) -> tuple[ShareLink, LibraryConnection]:
    """The link, if it still works (public links on, not revoked, not expired)."""
    gone = HTTPException(status.HTTP_404_NOT_FOUND, "This link doesn't work any more")
    if len(token) > 64 or not _out(settings, await sharing.get_settings(db)).enabled:
        raise gone
    link = await db.scalar(
        select(ShareLink).where(ShareLink.token_hash == sharing.token_hash(token))
    )
    if link is None or link.revoked_at is not None:
        raise gone
    if link.expires_at is not None and link.expires_at <= dt.datetime.now(dt.UTC):
        raise gone
    conn = await db.get(LibraryConnection, link.connection_id)
    if conn is None:
        raise gone
    return link, conn


async def shared_tracks(db: AsyncSession, link: ShareLink, conn: LibraryConnection) -> list[Track]:
    """Its songs, as its maker can see them (an album's in order, a mix's as it was made). A
    soniverse has none: nothing on it plays."""
    if link.kind == "soniverse":
        return []
    state, cond, where = visible(Track, link.user_id, conn)
    if link.songs is not None:
        rows = await db.scalars(
            select(Track).join(state, cond).where(*where, Track.item_key.in_(link.songs))
        )
        found = {t.item_key: t for t in rows}
        return [found[k] for k in link.songs if k in found]
    key = Track.album_item_key if link.kind == "album" else Track.item_key
    rows = await db.scalars(
        select(Track)
        .join(state, cond)
        .where(*where, key == link.item_key)
        .order_by(Track.disc.nulls_last(), Track.number.nulls_last(), Track.title)
    )
    return list(rows)


@public_router.get("/{token}", response_model=PublicShareOut)
async def public_share(
    token: str, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> PublicShareOut:
    link, conn = await _live(db, settings, token)
    tracks = await shared_tracks(db, link, conn)
    if not tracks and link.kind != "soniverse":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link doesn't work any more")
    # Opened: for its maker's numbers (who by country, not by address).
    visitor = await sharing.seen(db, settings, link.id, _address(request))
    if await sharing.is_new_open(db, link.id, visitor):
        link.opens += 1
        link.last_opened_at = dt.datetime.now(dt.UTC)
    await db.commit()
    if link.kind == "soniverse":
        by = await db.get(User, link.user_id)
        response.headers.update(PUBLIC)
        return PublicShareOut(
            kind=link.kind,
            title=link.title,
            artist=None,
            year=None,
            by=by.username if by else "Someone",
            expires_at=link.expires_at,
            tracks=[],
            soniverse=_options(link),
        )
    year = None
    album_key = link.item_key if link.kind == "album" else tracks[0].album_item_key
    if album_key is not None and link.songs is None:
        album = await db.get(Album, (conn.library_id, album_key))
        year = album.year if album else None
    by = await db.get(User, link.user_id)
    response.headers.update(PUBLIC)
    if link.songs is not None:  # a mix: each song's own artist
        artists = await _artists(db, conn.library_id, tracks)
        return PublicShareOut(
            kind=link.kind,
            title=link.title,
            artist=link.subtitle,
            year=None,
            by=by.username if by else "Someone",
            expires_at=link.expires_at,
            tracks=[
                PublicTrack(
                    n=i, title=t.title, artist=artists.get(t.item_key), duration_ms=t.duration_ms
                )
                for i, t in enumerate(tracks)
            ],
            look=MixLook.model_validate(link.look or {"title": link.title}),
            picture=await db.scalar(
                select(ShareLink.picture.is_not(None)).where(ShareLink.id == link.id)
            )
            or False,
        )
    return PublicShareOut(
        kind=link.kind,
        title=link.title,
        artist=link.subtitle,
        year=year,
        by=by.username if by else "Someone",
        expires_at=link.expires_at,
        tracks=[
            PublicTrack(
                n=i,
                title=t.title,
                artist=t.original_title or link.subtitle,
                duration_ms=t.duration_ms,
            )
            for i, t in enumerate(tracks)
        ],
    )


async def _artists(db: AsyncSession, library_id: int, tracks: list[Track]) -> dict[int, str]:
    """Each song's artist, as it's credited (its own credit, or its artist's name)."""
    keys = {t.artist_item_key for t in tracks if t.artist_item_key is not None}
    names = dict(
        (
            await db.execute(
                select(Artist.item_key, Artist.title).where(
                    Artist.library_id == library_id, Artist.item_key.in_(keys)
                )
            )
        ).all()
    )
    out: dict[int, str] = {}
    for t in tracks:
        name = t.original_title or names.get(t.artist_item_key or -1)
        if name:
            out[t.item_key] = name
    return out


@public_router.get(
    "/{token}/font",
    response_class=FileResponse,
    responses={200: {"content": {"font/ttf": {}}}, 404: {}},
)
async def public_font(token: str, db: DbDep, settings: SettingsDep, http: HttpDep) -> FileResponse:
    """A mix's handwriting, when it's one of the fonts offered in Settings (not one that comes
    with the app): its file, from this server. Only that one, and only while it's offered."""
    link, _ = await _live(db, settings, token)
    hand = str((link.look or {}).get("hand") or "")
    family = hand.removeprefix("font:")
    offered = {n for names in (await get_fonts(db)).values() for n in names}
    if not hand.startswith("font:") or family not in offered:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No font of its own")
    try:
        path = await font_path(http, settings.data_dir / "fonts", family)
    except FontError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return FileResponse(
        path, media_type="font/ttf", headers={**PUBLIC, "Cache-Control": "public, max-age=86400"}
    )


@public_router.get(
    "/{token}/cover",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def public_cover(
    token: str,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    size: Annotated[int, Query(ge=64, le=1600)] = 800,
) -> RawResponse:
    link, conn = await _live(db, settings, token)
    if link.kind == "soniverse":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover")
    if link.songs is not None:  # a mix: its own picture, if it has one
        picture = await db.scalar(
            select(ShareLink).options(undefer(ShareLink.picture)).where(ShareLink.id == link.id)
        )
        if picture is None or picture.picture is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
        return RawResponse(picture.picture, media_type="image/jpeg", headers=PUBLIC)
    if link.kind == "album":
        album = await db.get(Album, (conn.library_id, link.item_key))
        thumb = album.thumb if album else None
    else:
        track = await db.get(Track, (conn.library_id, link.item_key))
        album = (
            await db.get(Album, (conn.library_id, track.album_item_key))
            if track and track.album_item_key
            else None
        )
        thumb = (album.thumb if album else None) or (track.thumb if track else None)
    if not thumb:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover")
    try:
        body, media_type = await connection_client(conn, cipher, settings, http).photo(thumb, size)
    except LibraryError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover") from exc
    return RawResponse(body, media_type=media_type, headers=PUBLIC)


@public_router.get("/{token}/soniverse", response_model=SoniverseOut)
async def public_soniverse(
    token: str, response: Response, db: DbDep, settings: SettingsDep
) -> SoniverseOut:
    """A soniverse's link: its maker's map, with only what the link shows (no names: empty;
    no tracks: 0), and the artists numbered 0 up instead of by their keys."""
    link, conn = await _live(db, settings, token)
    if link.kind != "soniverse":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a soniverse")
    shows = _options(link) or SoniverseShareOptions()
    whole = await soniverse_of(db, link.user_id, conn)
    number = {a.key: i for i, a in enumerate(whole.artists)}
    response.headers.update(PUBLIC)
    return SoniverseOut(
        state=whole.state,
        artists=[
            SoniverseArtistOut(
                key=number[a.key],
                name=a.name if shows.names else "",
                tracks=a.tracks if shows.tracks else 0,
                genre=a.genre,
                style=a.style,
                p3=a.p3,
                p2=a.p2,
                crowd3=a.crowd3,
                crowd2=a.crowd2,
                near=[number[k] for k in a.near if k in number],
            )
            for a in whole.artists
        ],
    )


@public_router.get("/{token}/tracks/{n}/stream", response_class=StreamingResponse)
async def public_stream(
    token: str,
    n: int,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: StreamHttpDep,
    cipher: CipherDep,
) -> StreamingResponse:
    """A song on the link, in ranges (listening, not a file to save): within the link's
    bandwidth a day."""
    link, conn = await _live(db, settings, token)
    limits = await sharing.get_settings(db)
    tracks = await shared_tracks(db, link, conn)
    if not 0 <= n < len(tracks):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such track")
    if sharing.over_bandwidth(link, limits.bandwidth_mb):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "This link has played enough today")
    byte_range = request.headers.get("range")
    listener = _address(request)
    if await sharing.is_new_play(db, settings, link.id, n, listener, byte_range):
        link.plays += 1
        await sharing.seen(db, settings, link.id, listener)
    await release(db)  # (converting, and Plex answering, can take a while)

    # A stranger's listening isn't the maker's (no play). Above the admin's cap, converted.
    client = playing_client(conn, cipher, settings, http)
    target = transcode.capped(tracks[n], limits.quality)
    if target is not None:
        resp = await stream_converted(settings, client, tracks[n], target, byte_range)
    else:
        resp = await stream_file(client, tracks[n], byte_range, None)
    resp.body_iterator = metered(_counted(link.id, resp.body_iterator), None)
    resp.headers.update({"X-Robots-Tag": "noindex, nofollow", "Content-Disposition": "inline"})
    return resp


SAVE_EVERY = 1_000_000  # bytes sent between two writes of a link's total


async def _counted(link_id: int, body: Any) -> AsyncIterator[bytes]:
    """`body`, with what it sends counted: into the link's total and its allowance for the
    day, a megabyte at a time and when the stream ends (not a write to the database for every
    64 kB)."""
    unsaved = 0

    async def save() -> None:
        nonlocal unsaved
        size, unsaved = unsaved, 0
        if size:
            async with get_sessionmaker()() as db:
                await db.execute(sharing.sent(link_id, size))
                await db.commit()

    try:
        async with aclosing(body):  # (the response's own generator: its clean-up runs)
            async for chunk in body:
                unsaved += len(chunk)
                if unsaved >= SAVE_EVERY:
                    await save()
                yield chunk
    finally:
        await asyncio.shield(save())  # (also when the listener has gone)


@public_router.post(
    "/{token}/listened",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[rate_limit("share-listened", 20, 60)],
)
async def public_listened(
    token: str, body: ListenedIn, db: DbDep, settings: SettingsDep
) -> Response:
    """The page has been playing for a while: its maker sees how long it was listened to."""
    link, _ = await _live(db, settings, token)
    link.listened_s += body.seconds
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _address(request: Request) -> str:
    return request.client.host if request.client else ""
