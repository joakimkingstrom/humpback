"""An artist's fanart.tv background and logo (Play mode's artist pages), and the ones the
server's owner chooses for them (the pencil on their page; Settings → Play → Artists' headers)."""

from __future__ import annotations

import hashlib
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel, Field

from humpback import artist_art, discover_art, own_library
from humpback.api.deps import DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.artwork import MAX_UPLOAD, candidates_out, get_artist, owner_connection
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas.artwork import CandidatesOut
from humpback.artwork.images import LogoAdjust
from humpback.artwork.service import SourceSpec
from humpback.artwork.text import TextLogo
from humpback.db.instance import get_cover_sources_off

router = APIRouter(prefix="/api/libraries/{library_id}/library/artists", tags=["library"])


class ChoiceOut(BaseModel):
    id: str = Field(description="fanart.tv's number for it.")
    likes: int
    servers: int = Field(default=0, description="How many other servers chose it.")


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
    search: bool = Field(default=False, description="It can be looked for with the image search.")
    adjust: LogoAdjust | None = Field(
        default=None,
        description="A logo: how the one the artist has now was adjusted (null: it wasn't).",
    )
    pick: str = Field(
        default="popular",
        description="How it's picked where nobody chose: popular, random (of the most popular, "
        "kept until picked again) or shuffle (any of fanart.tv's, as often as set).",
    )
    shown: str | None = Field(
        default=None,
        description="Which of fanart.tv's shows where nobody chose (the one picked at random, "
        "else the most popular): what locking it keeps.",
    )
    zoom: float = Field(default=1.0, description="A header picture: how far it's zoomed in.")
    across: float = Field(
        default=0.5, description="A header picture: how far across it the middle shown is."
    )


class ChoiceIn(BaseModel):
    """One of fanart.tv's (`id`), one the image search found (`token`), or a text logo made
    here (`text`, a logo)."""

    id: str | None = Field(default=None, pattern=artist_art.PICTURE_ID.pattern)
    token: str | None = Field(default=None, max_length=4096)
    text: TextLogo | None = None


class LogoSourceIn(BaseModel):
    id: str | None = Field(
        default=None, pattern=artist_art.PICTURE_ID.pattern, description="One of fanart.tv's."
    )
    version: int | None = Field(default=None, description="One chosen for the header before.")


class LogoSourceOut(BaseModel):
    source: SourceSpec = Field(description="To preview and apply as the round picture's source.")
    adjust: LogoAdjust | None = Field(description="How the logo is adjusted in the header.")


class SpotIn(BaseModel):
    spot: float | None = Field(ge=0, le=1, description="How far down the picture; null: as it was.")
    zoom: float = Field(default=1.0, ge=1, le=8, description="How far it's zoomed in (1: not).")
    across: float = Field(default=0.5, ge=0, le=1, description="How far across the middle is.")


class VersionOut(BaseModel):
    """A picture or logo chosen for the artist here, kept."""

    id: int
    source: str = Field(description="fanart, search, upload, or kept (the one it had by itself).")
    ref: str | None = Field(description="fanart.tv's id for it, or where a search found it.")
    by: str | None = Field(description="Who chose it (null: no longer known).")
    at: str = Field(description="When it was chosen (ISO 8601).")
    view: SpotIn | None = Field(description="A header picture: which part showed.")
    kept: bool = Field(description="It can be used again: its picture is kept, or fetchable.")


class VersionsOut(BaseModel):
    versions: list[VersionOut] = Field(description="Newest first.")
    current: int | None = Field(
        description="The version the artist has now (null: none chosen, it's picked by itself)."
    )


@router.post(
    "/{item_key}/fanart/text-logo",
    response_class=RawResponse,
    responses={200: {"content": {"image/png": {}}}},
    dependencies=[rate_limit("text-logo", limit=300, window=60)],
)
async def preview_text_logo(
    library_id: int,
    item_key: int,
    body: TextLogo,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> RawResponse:
    """A text logo as it would be, before it's chosen. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    await get_artist(db, user, conn, item_key)
    try:
        png = await artist_art.text_logo(db, http, settings, body)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return RawResponse(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/{item_key}/fanart/pick-again", status_code=status.HTTP_204_NO_CONTENT)
async def pick_artist_fanart_again(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> None:
    """Pick the artist's header picture and logo again at random, where nobody here chose
    them (random popular and shuffle). The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    await artist_art.pick_again(db, http, settings, artist)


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
    search = bool(settings.searxng_url) and "search" not in await get_cover_sources_off(db)
    pick = await own_library.picture_pick(db)
    try:
        found, chosen = await artist_art.choices(db, http, settings, artist, kind)
    except artist_art.NoChoice as exc:
        return ChoicesOut(choices=[], chosen=None, note=str(exc), search=search, pick=pick)
    mbid = artist.mbid
    if not mbid:
        try:
            mbid = await artist_art._mbid(db, http, settings, artist)
        except artist_art.NoChoice:
            mbid = None
    view = artist_art.view_of(settings, mbid) if kind == "background" else (None, 1.0, 0.5)
    adjusted = artist_art.adjustment(settings, mbid) if kind == "logo" else None
    return ChoicesOut(
        adjust=adjusted,
        choices=[ChoiceOut(**one) for one in found],
        chosen=chosen,
        pick=pick,
        shown=artist_art.shown(settings, mbid, kind, found),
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


@router.get("/{item_key}/fanart/logo/search", response_model=CandidatesOut)
async def artist_logo_search(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> CandidatesOut:
    """Logos from the image search to choose from (`token` goes back to choose one): of the
    artist, or what `q` asks for. Only ones with a see-through background: each is looked at,
    so it takes a while the first time. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    if "search" in await get_cover_sources_off(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "An admin has turned this source off.")
    try:
        found, note = await artist_art.logos_by_search(db, http, settings, artist, q)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return candidates_out(settings, library_id, found, note)


@router.get(
    "/{item_key}/fanart/logo/draft",
    response_class=RawResponse,
    responses={200: {"content": {"image/png": {}}}, 422: {}},
)
async def artist_logo_draft(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    token: Annotated[str, Query(max_length=4096)],
) -> RawResponse:
    """A logo the image search found, to look at in the header before saving it. Nothing is
    kept. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    await get_artist(db, user, conn, item_key)
    try:
        body = await artist_art.found_logo(http, settings, token)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return RawResponse(
        body,
        media_type=discover_art.media_type(body),
        headers={"Cache-Control": "private, max-age=600"},
    )


@router.get(
    "/{item_key}/fanart/logo/plain",
    response_class=RawResponse,
    responses={200: {"content": {"image/png": {}}}, 404: {}},
)
async def artist_logo_plain(
    library_id: int, item_key: int, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> RawResponse:
    """The logo the artist has now, before it was adjusted: what the adjustments are drawn
    over in the editor. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    mbid = artist.mbid
    if not mbid:
        try:
            mbid = await artist_art._mbid(db, http, settings, artist)
        except artist_art.NoChoice:
            mbid = None
    body = artist_art.plain_logo(settings, mbid)
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No logo")
    return RawResponse(
        body,
        media_type=discover_art.media_type(body),
        headers={"Cache-Control": "private, no-cache"},
    )


@router.post("/{item_key}/fanart/logo/source", response_model=LogoSourceOut)
async def artist_logo_source(
    library_id: int,
    item_key: int,
    body: LogoSourceIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> LogoSourceOut:
    """A header logo as a source for the artist's round picture, so both use the same logo:
    one of fanart.tv's (`id`), one chosen before (`version`), or the one the header has now
    (neither). The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        source, adjust = await artist_art.logo_source(
            db, http, settings, artist, body.id, body.version
        )
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return LogoSourceOut(source=source, adjust=adjust)


@router.put("/{item_key}/fanart/logo/adjust", status_code=status.HTTP_204_NO_CONTENT)
async def artist_logo_adjust(
    library_id: int,
    item_key: int,
    body: LogoAdjust,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> None:
    """Adjust the logo chosen for the artist: contrast, invert, greyscale, all white, or a
    tint. Always from the logo as it was chosen; nothing changed undoes any adjusting. The
    server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        await artist_art.adjust(db, http, settings, artist, body, user.id)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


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
        await artist_art.set_spot(
            db, http, settings, artist, body.spot, body.zoom, body.across, user.id
        )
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
    most liked; or one the image search found; or (a logo) a text logo. The server's owner
    only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        if body.id is not None:
            await artist_art.choose(db, http, settings, artist, kind, body.id, user.id)
        elif body.token is not None:
            await artist_art.choose_found(db, http, settings, artist, body.token, user.id, kind)
        elif body.text is not None and kind == "logo":
            await artist_art.choose_text(db, http, settings, artist, body.text, user.id)
        else:
            raise artist_art.NoChoice(
                "Say which picture: one of fanart.tv's, one found, or (a logo) a text."
            )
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
        await artist_art.upload(db, http, settings, artist, kind, bytes(raw), user.id)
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
    """Unlocked: back to what's picked by itself, fanart.tv's most liked. What was chosen
    stays in the versions. The server's owner only."""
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


@router.get("/{item_key}/fanart/{kind}/versions", response_model=VersionsOut)
async def artist_fanart_versions(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> VersionsOut:
    """Every header picture or logo chosen for the artist here, newest first, and which it
    has now. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        found, current = await artist_art.versions(db, http, settings, artist, kind)
    except artist_art.NoChoice:
        return VersionsOut(versions=[], current=None)
    return VersionsOut(
        versions=[
            VersionOut(
                id=v.id,
                source=v.source,
                ref=v.ref,
                by=by,
                at=v.created_at.isoformat(),
                view=SpotIn(**v.view) if v.view else None,
                kept=bool(v.sha256) or (v.source == "fanart" and bool(v.ref)),
            )
            for v, by in found
        ],
        current=current,
    )


@router.get(
    "/{item_key}/fanart/{kind}/versions/{version_id}",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 404: {}},
)
async def artist_fanart_version(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    version_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    small: bool = False,
) -> RawResponse:
    """One version's picture: whole, or a small copy (`small`). The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    body = await artist_art.version_picture(
        db, http, settings, artist, kind, version_id, small=small
    )
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not kept")
    return RawResponse(
        body,
        media_type=discover_art.media_type(body),
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.post(
    "/{item_key}/fanart/{kind}/versions/{version_id}/use",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def use_artist_fanart_version(
    library_id: int,
    item_key: int,
    kind: artist_art.Kind,
    version_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> None:
    """Make one of the artist's versions its header picture or logo again, locked, with the
    part that showed. The server's owner only."""
    conn = await owner_connection(db, user, library_id)
    artist = await get_artist(db, user, conn, item_key)
    try:
        await artist_art.use_version(db, http, settings, artist, kind, version_id, user.id)
    except artist_art.NoChoice as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
