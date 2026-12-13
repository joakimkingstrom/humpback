"""An artist's fanart.tv background and logo (Play mode's artist pages), and the ones the
server's owner chooses for them (the pencil on their page; Settings → Play → Artists' headers)."""

from __future__ import annotations

import hashlib
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel, Field

from humpback import artist_art, discover_art
from humpback.api.deps import DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.routes.artwork import MAX_UPLOAD, candidates_out, get_artist, owner_connection
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas.artwork import CandidatesOut
from humpback.db.instance import get_cover_sources_off

router = APIRouter(prefix="/api/libraries/{library_id}/library/artists", tags=["library"])


class ChoiceOut(BaseModel):
    id: str = Field(description="fanart.tv's number for it.")
    likes: int


class ChoicesOut(BaseModel):
    """An artist's header pictures or logos to choose from (logos: only ones with a
    see-through background)."""

    choices: list[ChoiceOut]
    chosen: str | None = Field(
        description="The one chosen: its id, 'upload' for an uploaded one, 'search' for one "
        "the image search found, or null: the most liked, by itself."
    )
    note: str | None = Field(default=None, description="Why there are none to choose from.")
    spot: float | None = Field(
        default=None,
        description="A header picture: which part shows, as how far down the whole picture "
        "the middle of the header's usual size is (0 to 1). Null: not chosen.",
    )
    search: bool = Field(
        default=False, description="A header picture can be looked for with the image search."
    )
    zoom: float = Field(default=1.0, description="A header picture: how far it's zoomed in.")
    across: float = Field(
        default=0.5, description="A header picture: how far across it the middle shown is."
    )


class ChoiceIn(BaseModel):
    """One of fanart.tv's (`id`), or one the image search found (`token`)."""

    id: str | None = Field(default=None, pattern=artist_art.PICTURE_ID.pattern)
    token: str | None = Field(default=None, max_length=4096)


class SpotIn(BaseModel):
    spot: float | None = Field(ge=0, le=1, description="How far down the picture; null: as it was.")
    zoom: float = Field(default=1.0, ge=1, le=8, description="How far it's zoomed in (1: not).")
    across: float = Field(default=0.5, ge=0, le=1, description="How far across the middle is.")


@router.get("/{item_key}/fanart/{kind}/choices", response_model=ChoicesOut)
async def artist_fanart_choices(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> ChoicesOut:
    """The header pictures (`background`) or logos fanart.tv has for the artist, the most
    liked first, and which is chosen. Logos only with a see-through background. The server's
    owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    search = (
        kind == "background"
        and bool(settings.searxng_url)
        and "search" not in await get_cover_sources_off(db)
    )
    try:
        found, chosen = await artist_art.choices(db, http, settings, artist, kind)
    except artist_art.NoChoice as exc:
        return ChoicesOut(choices=[], chosen=None, note=str(exc), search=search)
    mbid = artist.mbid if kind == "background" else None
    if kind == "background" and not mbid:
        try:
            mbid = await artist_art._mbid(db, http, settings, artist)
        except artist_art.NoChoice:
            mbid = None
    view = artist_art.view_of(settings, mbid) if kind == "background" else (None, 1.0, 0.5)
    return ChoicesOut(
        choices=[ChoiceOut(**one) for one in found],
        chosen=chosen,
        spot=view[0],
        search=search,
        zoom=view[1],
        across=view[2],
    )


@router.get("/{item_key}/fanart/background/search", response_model=CandidatesOut)
async def artist_header_search(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> CandidatesOut:
    """Pictures from the image search to choose a header picture from (`token` goes back to
    choose one): of the artist, or what `q` asks for. Only ones wide enough for a header,
    wide and big ones first. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    if "search" in await get_cover_sources_off(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "An admin has turned this source off.")
    try:
        found, note = await artist_art.found_by_search(db, http, settings, artist, q)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return candidates_out(settings, library_id, found, note)


@router.get(
    "/{item_key}/fanart/background/draft",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 422: {}},
)
async def artist_header_draft(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    id: Annotated[str | None, Query(pattern=artist_art.PICTURE_ID.pattern)] = None,
    token: Annotated[str | None, Query(max_length=4096)] = None,
) -> RawResponse:
    """A picture that could become the artist's header picture, whole, to look at (and
    choose a part of) before saving it: one of fanart.tv's (`id`) or one the image search
    found (`token`). Nothing is kept. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    if (id is None) == (token is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Say which picture.")
    try:
        body = await artist_art.draft(db, http, settings, artist, id, token)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return RawResponse(
        body,
        media_type=discover_art.media_type(body),
        headers={"Cache-Control": "private, max-age=600"},
    )


@router.get(
    "/{item_key}/fanart/background/whole",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 404: {}},
)
async def artist_header_whole(
    library_id: int, item_key: int, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> RawResponse:
    """The artist's header picture before any cutting to a header's shape: for choosing
    which part shows. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    body = await artist_art.whole_picture(db, http, settings, artist)
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    return RawResponse(
        body,
        media_type=discover_art.media_type(body),
        headers={"Cache-Control": "private, no-cache"},
    )


@router.put("/{item_key}/fanart/background/spot", status_code=status.HTTP_204_NO_CONTENT)
async def artist_header_spot(
    library_id: int,
    item_key: int,
    body: SpotIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> None:
    """Choose which part of the artist's header picture shows at the header's usual size
    (taller sizes grow from it, equally up and down as far as the picture goes). It goes
    for whichever picture the header has. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        await artist_art.set_spot(db, http, settings, artist, body.spot, body.zoom, body.across)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get(
    "/{item_key}/fanart/{kind}/choices/{picture_id}",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 404: {}},
)
async def artist_fanart_choice(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    picture_id: str,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> RawResponse:
    """A small copy of one of the pictures listed."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    body = await artist_art.preview(db, http, settings, artist, kind, picture_id)
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such picture")
    return RawResponse(
        body,
        media_type=discover_art.media_type(body),
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.put("/{item_key}/fanart/{kind}", status_code=status.HTTP_204_NO_CONTENT)
async def choose_artist_fanart(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    body: ChoiceIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> None:
    """Make one of fanart.tv's pictures the artist's header picture or logo, in place of the
    most liked; or, for a header picture, one the image search found. The server's owner
    only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        if body.id is not None:
            await artist_art.choose(db, http, settings, artist, kind, body.id)
        elif body.token is not None and kind == "background":
            await artist_art.choose_found(db, http, settings, artist, body.token)
        else:
            raise artist_art.NoChoice("Say which picture: one of fanart.tv's, or one found.")
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.post(
    "/{item_key}/fanart/{kind}",
    status_code=status.HTTP_204_NO_CONTENT,
    openapi_extra={"requestBody": {"content": {"application/octet-stream": {}}, "required": True}},
)
async def upload_artist_fanart(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> None:
    """Upload a header picture or a logo for the artist (the raw bytes as the request body);
    a logo needs a see-through background. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_UPLOAD:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Images can be up to 15 MB.")
    try:
        await artist_art.upload(db, http, settings, artist, kind, bytes(raw))
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.delete("/{item_key}/fanart/{kind}", status_code=status.HTTP_204_NO_CONTENT)
async def unchoose_artist_fanart(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> None:
    """Back to fanart.tv's most liked. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        await artist_art.unchoose(db, http, settings, artist, kind)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get(
    "/{item_key}/fanart/{kind}",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 304: {}, 404: {}},
)
async def artist_fanart(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> RawResponse:
    """The artist's header picture or logo: the one the owner chose for it, else fanart.tv's
    the most liked (404: none, or fanart.tv isn't set up). Checked with the server each time
    it's shown, since the owner can change it."""
    conn = await get_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    body = await artist_art.picture(db, http, settings, artist, kind)
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    tag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
    headers = {"Cache-Control": "private, no-cache", "ETag": tag}
    if request.headers.get("if-none-match") == tag:
        return RawResponse(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return RawResponse(body, media_type=discover_art.media_type(body), headers=headers)
