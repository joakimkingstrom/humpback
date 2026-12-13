"""Playlist images: a server's presets (its owner changes them), and previews of an image."""

from __future__ import annotations

import asyncio
import base64
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from humpback import musicbrainz, unsplash
from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.artwork import owner_connection
from humpback.api.routes.libraries import connection_client, get_connection
from humpback.artwork.images import ImageError, thumbnail
from humpback.db.instance import get_fonts, get_unsplash_access_key
from humpback.db.models import Album, Artist, LibraryConnection, PlaylistArtPreset, Track
from humpback.playlists import images
from humpback.playlists.artwork import ArtStyle
from humpback.plex.server import AnyClient

router = APIRouter(prefix="/api/libraries/{library_id}/playlist-art", tags=["playlists"])


class PlaylistArtPresetOut(BaseModel):
    id: int
    name: str
    style: ArtStyle
    is_default: bool = Field(description="Used for playlists made in one click.")
    for_gigs: bool = Field(description="Used for pre- and post-gig playlists.")


class PlaylistArtPresetIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    style: ArtStyle


class PresetRoleIn(BaseModel):
    role: Literal["default", "gigs"]


class ArtPreviewIn(BaseModel):
    style: ArtStyle
    title: Annotated[str, Field(max_length=200)]
    seed: int = 0
    size: Annotated[int, Field(ge=120, le=1000)] = 500
    artist_key: int | None = Field(
        default=None, description="Whose photo, for an artist photo (else the top artist)."
    )
    photo: str | None = Field(
        default=None, description="A chosen fanart.tv photo (else one at random, by the seed)."
    )
    upload: str | None = Field(default=None, description="An uploaded image instead.")
    unsplash_url: str | None = Field(default=None, description="An Unsplash photo instead.")
    name_on_image: bool = Field(default=True, description="False: the image alone.")
    songs: list[int] | None = Field(
        default=None,
        max_length=500,
        description="A mix's tracks: a picture of album covers uses their albums' covers.",
    )


class ArtPreviewOut(BaseModel):
    image: str = Field(description="The image, as a data: URL (JPEG).")
    fits: bool = Field(description="False: the name is too long to read, and was cut.")
    shown: str = Field(description="The name as the image shows it.")
    rows: int
    font_px: int = Field(description="How tall the letters are, at 1000 px.")
    photos: int = Field(description="How many photos the artist has on fanart.tv.")


def _out(preset: PlaylistArtPreset) -> PlaylistArtPresetOut:
    return PlaylistArtPresetOut.model_validate(images.preset_out(preset))


async def _check_font(db: DbDep, style: ArtStyle) -> None:
    offered = {name for names in (await get_fonts(db)).values() for name in names}
    if style.font not in offered:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That font isn't offered here (Settings → Text logo fonts).",
        )


async def _preset(db: DbDep, conn: LibraryConnection, preset_id: int) -> PlaylistArtPreset:
    preset = await db.get(PlaylistArtPreset, preset_id)
    if preset is None or preset.library_id != conn.library_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such preset")
    return preset


@router.get("/presets", response_model=list[PlaylistArtPresetOut])
async def list_presets(library_id: int, db: DbDep, user: UserDep) -> list[PlaylistArtPresetOut]:
    """The server's looks for playlist images (a starter set until its owner changes them)."""
    conn = await get_connection(db, user, library_id)
    return [_out(p) for p in await images.presets(db, conn.library_id)]


@router.post("/presets", response_model=PlaylistArtPresetOut, status_code=201)
async def add_preset(
    library_id: int, body: PlaylistArtPresetIn, db: DbDep, user: UserDep
) -> PlaylistArtPresetOut:
    conn = await owner_connection(db, user, library_id)
    await _check_font(db, body.style)
    existing = await images.presets(db, conn.library_id)
    preset = PlaylistArtPreset(
        library_id=conn.library_id,
        name=body.name.strip(),
        style=body.style.model_dump(),
        position=max((p.position for p in existing), default=0) + 1,
    )
    db.add(preset)
    await db.commit()
    return _out(preset)


@router.put("/presets/{preset_id}", response_model=PlaylistArtPresetOut)
async def update_preset(
    library_id: int, preset_id: int, body: PlaylistArtPresetIn, db: DbDep, user: UserDep
) -> PlaylistArtPresetOut:
    conn = await owner_connection(db, user, library_id)
    preset = await _preset(db, conn, preset_id)
    if body.style.font != ArtStyle.model_validate(preset.style).font:
        await _check_font(db, body.style)
    preset.name, preset.style = body.name.strip(), body.style.model_dump()
    await db.commit()
    return _out(preset)


@router.delete("/presets/{preset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_preset(library_id: int, preset_id: int, db: DbDep, user: UserDep) -> Response:
    conn = await owner_connection(db, user, library_id)
    preset = await _preset(db, conn, preset_id)
    if preset.is_default or preset.for_gigs:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This preset is in use as a default: make another one the default first.",
        )
    await db.delete(preset)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/presets/{preset_id}/role", response_model=list[PlaylistArtPresetOut])
async def set_role(
    library_id: int, preset_id: int, body: PresetRoleIn, db: DbDep, user: UserDep
) -> list[PlaylistArtPresetOut]:
    """Make a preset the default for one-click playlists, or the one for gig playlists."""
    conn = await owner_connection(db, user, library_id)
    chosen = await _preset(db, conn, preset_id)
    for preset in await images.presets(db, conn.library_id):
        if body.role == "default":
            preset.is_default = preset.id == chosen.id
        else:
            preset.for_gigs = preset.id == chosen.id
    await db.commit()
    return [_out(p) for p in await images.presets(db, conn.library_id)]


async def sample_covers(db: DbDep, client: AnyClient, library_id: int) -> list[bytes]:
    """Nine of the library's best-known albums' covers, for previews."""
    thumbs = await db.scalars(
        select(Album.thumb)
        .where(Album.library_id == library_id, Album.thumb.is_not(None))
        .order_by(Album.popularity.desc().nulls_last(), Album.item_key)
        .limit(9)
    )
    return await images.album_covers(client, [t for t in thumbs if t])


async def covers_of(
    db: DbDep, client: AnyClient, conn: LibraryConnection, songs: list[int]
) -> list[bytes]:
    """The covers of these tracks' albums (each once, in the tracks' order, up to nine)."""
    rows = (
        await db.execute(
            select(Track.item_key, Album.thumb)
            .join(
                Album,
                (Album.library_id == Track.library_id) & (Album.item_key == Track.album_item_key),
            )
            .where(
                Track.library_id == conn.library_id,
                Track.section_key.in_(conn.music_section_keys),
                Track.item_key.in_(songs),
                Album.thumb.is_not(None),
            )
        )
    ).all()
    thumb_of = {key: thumb for key, thumb in rows}
    thumbs = list(dict.fromkeys(t for k in songs if (t := thumb_of.get(k))))[:9]
    return await images.album_covers(client, thumbs)


async def artist_mbid(db: DbDep, library_id: int, artist_key: int | None) -> str | None:
    """The artist's MusicBrainz ID (the given one, else the library's best-known with one)."""
    query = select(Artist.mbid).where(Artist.library_id == library_id, Artist.mbid.is_not(None))
    if artist_key is not None:
        query = query.where(Artist.item_key == artist_key)
    else:
        query = query.order_by(Artist.popularity.desc().nulls_last(), func.random())
    for mbid in await db.scalars(query.limit(20)):
        if mbid and musicbrainz.MBID.fullmatch(mbid):
            return mbid
    return None


@router.post(
    "/preview",
    response_model=ArtPreviewOut,
    dependencies=[rate_limit("playlist-art-preview", limit=240, window=60)],
)
async def preview(
    library_id: int,
    body: ArtPreviewIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> ArtPreviewOut:
    """An image in a style, for a name: what it looks like, and whether the name fits."""
    conn = await get_connection(db, user, library_id)
    covers: list[bytes] = []
    photo: bytes | None = None
    photos = 0
    style = body.style
    if body.upload is not None:
        photo = images.read_upload(settings, body.upload)
        if photo is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That upload is gone; upload it again.")
        style = style.model_copy(update={"background": "artist"})
    elif body.unsplash_url is not None:
        if not body.unsplash_url.startswith(unsplash.IMAGES):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not an Unsplash photo")
        photo = await images.picture(http, body.unsplash_url)
        style = style.model_copy(update={"background": "artist"})
    elif body.style.background == "covers":
        client = connection_client(conn, cipher, settings, http)
        if body.songs:
            covers = await covers_of(db, client, conn, body.songs)
        if not covers:
            covers = await sample_covers(db, client, conn.library_id)
    elif body.style.background == "artist":
        mbid = await artist_mbid(db, conn.library_id, body.artist_key)
        urls = await images.artist_photos(db, http, settings, mbid) if mbid else []
        photos = len(urls)
        url = body.photo if body.photo in urls else images.pick(urls, body.seed)
        photo = await images.picture(http, url) if url else None
    jpeg, fit = await images.make(
        http,
        settings,
        style,
        body.title,
        seed=body.seed,
        side=body.size,
        pictures=images.Pictures(covers=covers, photo=photo),
        name=body.name_on_image,
    )
    return ArtPreviewOut(
        image="data:image/jpeg;base64," + base64.b64encode(jpeg).decode(),
        fits=fit.fits,
        shown=fit.shown,
        rows=len(fit.lines),
        font_px=fit.font_px,
        photos=photos,
    )


class ArtUploadOut(BaseModel):
    upload_id: str


@router.post(
    "/uploads",
    response_model=ArtUploadOut,
    dependencies=[rate_limit("playlist-art-upload", limit=30, window=60)],
    openapi_extra={"requestBody": {"content": {"application/octet-stream": {}}, "required": True}},
)
async def upload(
    library_id: int, request: Request, db: DbDep, user: UserDep, settings: SettingsDep
) -> ArtUploadOut:
    """Upload an image for a playlist (the raw bytes as the request body): cropped to a square."""
    await get_connection(db, user, library_id)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > images.MAX_UPLOAD:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Images can be up to 15 MB.")
    try:
        upload_id = await asyncio.to_thread(images.save_upload, settings, bytes(data))
    except ImageError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That file isn't an image we can read (PNG, JPEG, WebP, GIF).",
        ) from exc
    return ArtUploadOut(upload_id=upload_id)


class ArtistPhotoOut(BaseModel):
    url: str = Field(description="The photo on fanart.tv (to choose it).")
    thumb: str = Field(description="A small version, through Humpback: an API path.")


@router.get("/artist-photos", response_model=list[ArtistPhotoOut])
async def artist_photos(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    artist_key: Annotated[int, Query()],
) -> list[ArtistPhotoOut]:
    """An artist's photos on fanart.tv, to choose one for a playlist's image."""
    conn = await get_connection(db, user, library_id)
    mbid = await artist_mbid(db, conn.library_id, artist_key)
    urls = await images.artist_photos(db, http, settings, mbid) if mbid else []
    return [
        ArtistPhotoOut(
            url=url,
            thumb=(
                f"/api/libraries/{library_id}/playlist-art/artist-photo?{urlencode({'url': url})}"
            ),
        )
        for url in urls
    ]


@router.get(
    "/artist-photo",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    dependencies=[rate_limit("playlist-art-photo", limit=300, window=60)],
)
async def artist_photo(
    library_id: int,
    db: DbDep,
    user: UserDep,
    http: HttpDep,
    url: Annotated[str, Query(max_length=500)],
) -> Response:
    """A small version of a fanart.tv photo (fanart.tv's own preview), for choosing one."""
    await get_connection(db, user, library_id)
    if not url.startswith(images.FANART_ASSETS):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a fanart.tv photo")
    small = url.replace("/fanart/", "/preview/", 1)
    body = await images.picture(http, small) or await images.picture(http, url)
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "fanart.tv didn't send it")
    try:
        jpeg, kind = await asyncio.to_thread(thumbnail, body, 300)
    except ImageError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not an image") from exc
    return Response(jpeg, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


class UnsplashPhotoOut(BaseModel):
    id: str
    thumb: str = Field(description="A small version, on Unsplash (shown from there).")
    url: str = Field(description="The photo, to make the playlist's image from.")
    description: str
    photographer: str
    photographer_url: str
    page_url: str
    download_location: str = Field(description="To tell Unsplash when it's chosen.")


class UnsplashSearchOut(BaseModel):
    configured: bool = Field(description="False: no Unsplash key (Settings → Services).")
    results: list[UnsplashPhotoOut]
    pages: int


class UnsplashChosenIn(BaseModel):
    download_location: Annotated[str, Field(max_length=1000)]


@router.get(
    "/unsplash",
    response_model=UnsplashSearchOut,
    dependencies=[rate_limit("playlist-art-unsplash", limit=30, window=60)],
)
async def search_unsplash(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    page: Annotated[int, Query(ge=1, le=50)] = 1,
) -> UnsplashSearchOut:
    """Photos on Unsplash for a playlist's image."""
    await get_connection(db, user, library_id)
    key, _ = await get_unsplash_access_key(db, settings)
    if not key:
        return UnsplashSearchOut(configured=False, results=[], pages=0)
    try:
        found, pages = await unsplash.search(http, settings.unsplash_api_url, key, q.strip(), page)
    except unsplash.UnsplashError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return UnsplashSearchOut(
        configured=True, results=[UnsplashPhotoOut(**vars(p)) for p in found], pages=pages
    )


@router.post("/unsplash/chosen", status_code=status.HTTP_204_NO_CONTENT)
async def unsplash_chosen(
    library_id: int,
    body: UnsplashChosenIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> Response:
    """Tell Unsplash a photo was chosen (it counts downloads), as its guidelines ask."""
    await get_connection(db, user, library_id)
    key, _ = await get_unsplash_access_key(db, settings)
    if key:
        try:
            await unsplash.downloaded(http, settings.unsplash_api_url, key, body.download_location)
        except unsplash.UnsplashError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
