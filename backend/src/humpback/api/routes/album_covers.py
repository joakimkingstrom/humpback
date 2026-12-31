"""Library → Edit → Album covers (server owners): the albums whose covers most need
replacing (none, or low resolution), better covers from open sources and web search, and
saving one for everyone using the library."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, false, func, or_, select

from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.artwork import candidates_out, job_out, owner_connection, start_job
from humpback.api.routes.auth import load_preferences
from humpback.api.routes.libraries import connection_client
from humpback.api.routes.statuses import searxng_healthy
from humpback.api.schemas import (
    LOW_RESOLUTIONS,
    AlbumBestOut,
    AlbumCoverFilter,
    AlbumCoverKeepIn,
    AlbumCoverOut,
    AlbumCoverPage,
    AlbumCoverSort,
    ArtworkJobOut,
    BestCoversJobIn,
    CandidatesOut,
)
from humpback.artwork import covers
from humpback.artwork import service as art
from humpback.artwork.covers import LOW, AlbumRef, CoverError, CoverSource
from humpback.artwork.fetch import FetchError
from humpback.artwork.sources import Candidate, SourceError
from humpback.db.instance import (
    get_cover_sources_off,
    get_fanart_api_key,
    get_tidal_client,
)
from humpback.db.models import Album, AlbumCover, Artist, LibraryConnection, Peer, User
from humpback.federation import friends, friends_artwork
from humpback.library.queries import like_pattern, visible
from humpback.plex.server import AnyClient
from humpback.plugins import pictures as plugin_pictures
from humpback.plugins import store as plugin_store
from humpback.worker import enqueue_cover_sizes

router = APIRouter(prefix="/api/libraries/{library_id}/artwork/albums", tags=["artwork"])


async def _best_sources(db: DbDep, wanted: Sequence[str]) -> list[str]:
    """The sources a best match may come from: those wanted that an admin hasn't turned off."""
    off = await get_cover_sources_off(db)
    return [s for s in wanted if s not in off]


class CoverRenderIn(BaseModel):
    source: art.SourceSpec
    square: bool = False


def _columns(low: int = LOW) -> tuple[Any, Any, Any]:
    """The cover's state, as SQL: missing, low (under `low` px on its shorter side), ok or
    unchecked."""
    cover = AlbumCover
    stale = or_(cover.thumb.is_(None), cover.thumb != Album.thumb, cover.checked_at.is_(None))
    shorter = func.least(cover.width, cover.height)
    state = case(
        (Album.thumb.is_(None), "missing"),
        (stale, "unchecked"),
        (cover.width.is_(None), "missing"),  # there, but not an image anyone can read
        (shorter < low, "low"),
        else_="ok",
    )
    kept = func.coalesce(cover.kept, false())
    return state, kept, shorter


def _check_low(low_px: int) -> None:
    if low_px not in LOW_RESOLUTIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "low_px is 600, 1000, or 1500.")


def _shown(show: str, q: str | None, state: Any, kept: Any) -> list[Any]:
    """The conditions for a filter and a search (as the list shows them)."""
    where: list[Any] = []
    if show == "needs":
        where += [state.in_(("missing", "low")), ~kept]
    elif show in ("missing", "low"):
        where += [state == show, ~kept]
    elif show == "ok":
        where.append(state == "ok")
    if q:
        like = like_pattern(q)
        where.append(
            or_(Album.title.ilike(like, escape="\\"), Artist.title.ilike(like, escape="\\"))
        )
    return where


async def _album(
    db: DbDep, user: User, conn: LibraryConnection, item_key: int
) -> tuple[Album, str | None]:
    state, cond, where = visible(Album, user.id, conn)
    row = (
        await db.execute(
            select(Album, Artist.title)
            .join(state, cond)
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Album.library_id,
                    Artist.item_key == Album.artist_item_key,
                ),
            )
            .where(*where, Album.item_key == item_key)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    return row[0], row[1]


@router.get("", response_model=AlbumCoverPage)
async def list_covers(
    library_id: int,
    db: DbDep,
    user: UserDep,
    show: AlbumCoverFilter = "needs",
    q: Annotated[str | None, Query(max_length=200)] = None,
    low_px: int = LOW,
    sort: AlbumCoverSort | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
) -> AlbumCoverPage:
    """Albums and their covers: by default those that most need a better one (no cover
    first, then the smallest), leaving out ones marked as fine. Low resolution is under
    `low_px` (600, 1000 or 1500) on the shorter side; `sort` orders them otherwise."""
    _check_low(low_px)
    conn = await owner_connection(db, user, library_id)
    vis, cond, where = visible(Album, user.id, conn)
    cover_state, kept, shorter = _columns(low_px)
    base = (
        select(Album, Artist.title, AlbumCover, cover_state.label("state"), kept.label("kept"))
        .join(vis, cond)
        .outerjoin(
            Artist,
            and_(Artist.library_id == Album.library_id, Artist.item_key == Album.artist_item_key),
        )
        .outerjoin(
            AlbumCover,
            and_(AlbumCover.library_id == Album.library_id, AlbumCover.item_key == Album.item_key),
        )
        .where(*where)
    )
    tally = (
        await db.execute(
            select(cover_state, kept, func.count())
            .select_from(Album)
            .join(vis, cond)
            .outerjoin(
                AlbumCover,
                and_(
                    AlbumCover.library_id == Album.library_id,
                    AlbumCover.item_key == Album.item_key,
                ),
            )
            .where(*where)
            .group_by(cover_state, kept)
        )
    ).all()
    counts = {"missing": 0, "low": 0, "ok": 0, "unchecked": 0, "kept": 0}
    for state_name, is_kept, n in tally:
        counts["kept" if is_kept and state_name in ("missing", "low") else state_name] += n
    if counts["unchecked"]:
        await enqueue_cover_sizes()  # measure them now rather than at the next sweep

    query = base.where(*_shown(show, q, cover_state, kept))
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    by_name = (
        func.lower(func.coalesce(Artist.title_sort, Artist.title, "")),
        func.lower(func.coalesce(Album.title_sort, Album.title)),
        Album.item_key,
    )
    smallest = (case((cover_state == "missing", 0), else_=1), shorter.asc().nulls_first())
    sort = sort or ("name" if show == "all" else "smallest")
    order = (
        by_name
        if sort == "name"
        else (Album.added_at.desc().nulls_last(), Album.item_key.desc())
        if sort == "added"
        else (AlbumCover.applied_at.desc().nulls_last(), *by_name)
        if sort == "changed"
        else (*smallest, *by_name)
    )
    rows = await db.execute(query.order_by(*order).offset(offset).limit(limit))
    names = await _servers(db)
    items = [_listed(*row, servers=names) for row in rows.all()]
    return AlbumCoverPage(items=items, total=total, counts=counts)


async def _servers(db: DbDep) -> dict[str, str]:
    """Paired servers' and plugins' names, by the source a cover from one is saved with
    (`friend:<id>`, `plugin:<id>`)."""
    rows = await db.execute(select(Peer.id, Peer.name))
    names = {f"{friends_artwork.FROM}{pid}": name for pid, name in rows}
    return names | await plugin_store.names(db)


def _listed(
    album: Album,
    artist: str | None,
    cover: AlbumCover | None,
    state: str,
    kept: bool,
    *,
    servers: dict[str, str],
) -> AlbumCoverOut:
    """An album and its cover, as the list shows them (no size until it's measured)."""
    return AlbumCoverOut(
        item_key=album.item_key,
        title=album.title,
        artist=artist,
        year=album.year,
        thumb=album.thumb,
        width=cover.width if cover and state != "unchecked" else None,
        height=cover.height if cover and state != "unchecked" else None,
        state=state,
        kept=bool(kept),
        source=cover.source if cover else None,
        source_name=servers.get(cover.source or "") if cover else None,
        applied_at=cover.applied_at if cover else None,
        added_at=album.added_at,
    )


async def _cover_row(db: DbDep, album: Album) -> AlbumCover:
    return await covers.cover_row(db, album)


def _cover_out(
    album: Album, artist: str | None, row: AlbumCover, servers: dict[str, str]
) -> AlbumCoverOut:
    size = (row.width or 0, row.height or 0)
    return AlbumCoverOut(
        item_key=album.item_key,
        title=album.title,
        artist=artist,
        year=album.year,
        thumb=album.thumb,
        width=row.width,
        height=row.height,
        state="missing" if not row.width else "low" if min(size) < LOW else "ok",
        kept=bool(row.kept),
        source=row.source,
        source_name=servers.get(row.source or ""),
        applied_at=row.applied_at,
    )


class CoverSourcesOut(BaseModel):
    sources: list[CoverSource]
    upload: bool = Field(default=True, description="A picture of one's own can be uploaded.")
    search: bool = Field(default=True, description="An admin hasn't turned the web search off.")


@router.get("/sources", response_model=CoverSourcesOut)
async def cover_sources(
    library_id: int, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> CoverSourcesOut:
    """The sources that can be used here: the open ones unless an admin turned them off;
    Tidal and fanart.tv once an admin has set them up (checked when saved); web search
    while SearXNG answers; paired servers while album covers are taken from one."""
    await owner_connection(db, user, library_id)
    off = await get_cover_sources_off(db)
    found: list[CoverSource] = [s for s in ("deezer", "itunes", "coverartarchive") if s not in off]
    if await get_tidal_client(db, settings) is not None:
        found.append("tidal")
    if (await get_fanart_api_key(db, settings))[0]:
        found.append("fanart")
    if await friends.taking(db, friends_artwork.KIND):
        found.append("servers")
    if (
        "search" not in off
        and settings.searxng_url
        and await searxng_healthy(http, settings.searxng_url)
    ):
        found.append("search")
    return CoverSourcesOut(sources=found, upload="upload" not in off, search="search" not in off)


NO_MBID = "MusicBrainz doesn't know this album by its name and artist, so {} can't be searched."


@router.get("/{item_key}", response_model=AlbumCoverOut)
async def get_cover(library_id: int, item_key: int, db: DbDep, user: UserDep) -> AlbumCoverOut:
    """One album and its cover, as the list has it (to change it from the album's page)."""
    conn = await owner_connection(db, user, library_id)
    vis, cond, where = visible(Album, user.id, conn)
    cover_state, kept, _shorter = _columns()
    row = (
        await db.execute(
            select(Album, Artist.title, AlbumCover, cover_state, kept)
            .join(vis, cond)
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Album.library_id,
                    Artist.item_key == Album.artist_item_key,
                ),
            )
            .outerjoin(
                AlbumCover,
                and_(
                    AlbumCover.library_id == Album.library_id,
                    AlbumCover.item_key == Album.item_key,
                ),
            )
            .where(*where, Album.item_key == item_key)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    if row[3] == "unchecked":
        await enqueue_cover_sizes()  # measure it now rather than at the next sweep
    return _listed(*row, servers=await _servers(db))


@router.get("/{item_key}/candidates", response_model=CandidatesOut)
async def candidates(
    library_id: int,
    item_key: int,
    source: CoverSource,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    q: Annotated[str | None, Query(max_length=300, description="Web search: own words.")] = None,
) -> CandidatesOut:
    """Covers for the album from one source (with a note when there are none)."""
    conn = await owner_connection(db, user, library_id)
    if source in await get_cover_sources_off(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "An admin has turned this source off.")
    album, artist = await _album(db, user, conn, item_key)
    ref = AlbumRef(album.title, artist, album.mbid)
    found: list[Candidate] = []
    note: str | None = None
    try:
        if source in ("coverartarchive", "fanart"):
            name = "the Cover Art Archive" if source == "coverartarchive" else "fanart.tv"
            api_key = None
            if source == "fanart":
                api_key, _ = await get_fanart_api_key(db, settings)
                if not api_key:
                    return CandidatesOut(
                        candidates=[],
                        note="fanart.tv isn't set up: an admin can add an API key in Settings.",
                    )
            cover = await _cover_row(db, album)
            mbids = [m for m in (album.mbid,) if m]
            if not mbids or source == "fanart":  # fanart.tv only knows release groups
                if found_group := await covers.release_group(db, http, settings, cover, ref):
                    mbids.append(found_group)
            await db.commit()
            if not mbids:
                note = NO_MBID.format(name)
            elif source == "coverartarchive":
                found = await covers.cover_art_archive(http, settings.coverartarchive_url, mbids)
                note = None if found else "The Cover Art Archive has no covers for this album yet."
            else:
                assert api_key
                found = await covers.fanart_covers(http, settings.fanart_api_url, api_key, mbids)
                note = None if found else "fanart.tv has no covers for this album yet."
            await covers.measure_candidates(http, found)  # neither says how big they are
        elif source == "deezer":
            found = await covers.deezer(http, settings.deezer_api_url, ref)
            note = None if found else "Deezer found nothing by that name."
        elif source == "itunes":
            found = await covers.itunes(http, settings.itunes_api_url, ref)
            note = None if found else "iTunes found nothing by that name."
            # Asked for at 3000 px, Apple sends its original when that's smaller: how big.
            await covers.measure_candidates(http, found, limit=15)
        elif source == "servers":
            if not album.mbid:
                note = (
                    "Paired servers' covers go by the album's MusicBrainz ID, and this one "
                    "has none."
                )
            else:
                found = await friends_artwork.candidates(db, album.mbid)
                note = None if found else "No paired server has a cover for this album."
        elif source == "tidal":
            client = await get_tidal_client(db, settings)
            if client is None:
                note = (
                    "Tidal isn't set up: an admin can add a Tidal client ID and secret in "
                    "Settings → Services → Artwork."
                )
            else:
                found = await covers.tidal(http, settings, client, ref)
                note = None if found else "Tidal found nothing by that name."
        else:
            if not settings.searxng_url:
                note = "Image search isn't set up on this instance (SEARXNG_URL)."
            else:
                words = (q or "").strip() or f"{artist or ''} {album.title} album cover".strip()
                found = await art.cached_search(db, http, settings.searxng_url, words, "cover")
    except (SourceError, art.ArtworkError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return candidates_out(settings, library_id, found, note)


@router.get("/{item_key}/plugins/{plugin_id}", response_model=CandidatesOut)
async def plugin_covers(
    library_id: int,
    item_key: int,
    plugin_id: str,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> CandidatesOut:
    """Covers for the album from a picture plugin that's on (one of its day's requests), to
    choose from like the other sources'."""
    conn = await owner_connection(db, user, library_id)
    album, artist = await _album(db, user, conn, item_key)
    try:
        group = await covers.release_group(
            db,
            http,
            settings,
            await _cover_row(db, album),
            AlbumRef(album.title, artist, album.mbid),
        )
    except SourceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await db.commit()
    artist_mbid = await db.scalar(
        select(Artist.mbid).where(
            Artist.library_id == album.library_id, Artist.item_key == album.artist_item_key
        )
    )
    values = {
        "album.mbid": group or "",
        "album.title": album.title or "",
        "artist.name": artist or "",
        "artist.mbid": artist_mbid or "",
    }
    try:
        found, note = await plugin_pictures.find(db, http, settings, plugin_id, "album", values)
    except plugin_pictures.NotOn as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return candidates_out(settings, library_id, found, note)


async def _render(
    db: DbDep,
    body: CoverRenderIn,
    album: Album,
    settings: SettingsDep,
    http: HttpDep,
    client: AnyClient,
) -> tuple[bytes, tuple[int, int], str, str | None]:
    """The cover as it would be saved: (JPEG, size, source, address)."""
    spec = body.source
    if spec.kind == "text":
        raise CoverError("Text images are for artists.")
    if spec.kind == "upload":
        path = art.uploads_dir(settings) / f"{spec.upload_id}.png"
        if not path.exists():
            raise CoverError("The upload has expired; upload the image again.")
        data, source, url = path.read_bytes(), "upload", None
    elif spec.kind == "current":
        if not album.thumb:
            raise CoverError("This album has no cover yet.")
        data, source, url = (
            await covers.image_bytes(http, client, f"library:{album.thumb}"),
            "library",
            None,
        )
    else:
        try:
            ref = art.unsign_ref(settings, spec.token or "")
        except art.ArtworkError as exc:
            raise CoverError(str(exc)) from exc
        data = await covers.picture_bytes(db, http, settings, client, ref)
        source = covers.source_of(ref)
        if source == "search":  # (or one of a picture plugin's)
            source = await plugin_pictures.source_of(db, settings, ref) or source
        url = None if ref.startswith(("library:", friends_artwork.FROM)) else ref
    jpeg, size = covers.cover_jpeg(data, body.square)
    return jpeg, size, source, url


@router.post(
    "/{item_key}/preview",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}},
    dependencies=[rate_limit("cover-preview", limit=120, window=60)],
)
async def preview(
    library_id: int,
    item_key: int,
    body: CoverRenderIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> RawResponse:
    """The cover as it would be saved (its size in X-Image-Width and X-Image-Height)."""
    conn = await owner_connection(db, user, library_id)
    album, _ = await _album(db, user, conn, item_key)
    try:
        jpeg, (w, h), _, _ = await _render(
            db, body, album, settings, http, connection_client(conn, cipher, settings, http)
        )
    except CoverError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return RawResponse(
        jpeg,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store",
            "X-Image-Width": str(w),
            "X-Image-Height": str(h),
            "Access-Control-Expose-Headers": "X-Image-Width, X-Image-Height",
        },
    )


@router.post("/{item_key}/apply", response_model=AlbumCoverOut)
async def apply(
    library_id: int,
    item_key: int,
    body: CoverRenderIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> AlbumCoverOut:
    """Make the cover the album's (kept by Humpback)."""
    conn = await owner_connection(db, user, library_id)
    album, artist = await _album(db, user, conn, item_key)
    client = connection_client(conn, cipher, settings, http)
    try:
        jpeg, size, source, url = await _render(db, body, album, settings, http, client)
        row = await covers.apply(db, client, album, jpeg, size, source, url, user.id)
    except CoverError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _cover_out(album, artist, row, await _servers(db))


@router.post(
    "/{item_key}/best",
    response_model=AlbumBestOut,
    dependencies=[rate_limit("cover-best", limit=20, window=60)],
)
async def apply_best(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> AlbumBestOut:
    """The best match saved: the biggest cover of this very album (same title and artist) on
    Deezer, iTunes, Tidal, the Cover Art Archive, and paired servers, at least 1000 x 1000."""
    conn = await owner_connection(db, user, library_id)
    album, artist = await _album(db, user, conn, item_key)
    try:
        result = await covers.apply_best(
            db, http, settings, connection_client(conn, cipher, settings, http),
            await get_tidal_client(db, settings), album, artist, user.id,
            await _best_sources(db, load_preferences(user).best_cover_sources),
        )  # fmt: skip
    except (CoverError, FetchError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    match = result.match
    return AlbumBestOut(
        outcome=result.outcome,
        cover=_cover_out(album, artist, result.cover, await _servers(db)) if result.cover else None,
        source=match.source if match else None,
        width=match.size[0] if match else None,
        height=match.size[1] if match else None,
        problems=result.problems,
    )


@router.post("/best", response_model=ArtworkJobOut, status_code=status.HTTP_201_CREATED)
async def start_best(
    library_id: int, body: BestCoversJobIn, db: DbDep, user: UserDep
) -> ArtworkJobOut:
    """Apply the best match to every album the list shows with this filter and search, or to
    the ticked ones (in the background, a few seconds an album). A cover is only replaced by
    a bigger one, so "ok" upgrades the fine ones where a bigger version is found."""
    _check_low(body.low_px)
    conn = await owner_connection(db, user, library_id)
    sources = await _best_sources(db, body.sources or load_preferences(user).best_cover_sources)
    if not sources:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Every source chosen has been turned off."
        )
    vis, cond, where = visible(Album, user.id, conn)
    cover_state, kept, shorter = _columns(body.low_px)
    keys = list(
        await db.scalars(
            select(Album.item_key)
            .join(vis, cond)
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Album.library_id,
                    Artist.item_key == Album.artist_item_key,
                ),
            )
            .outerjoin(
                AlbumCover,
                and_(
                    AlbumCover.library_id == Album.library_id,
                    AlbumCover.item_key == Album.item_key,
                ),
            )
            .where(
                *where,
                *(
                    [Album.item_key.in_(body.item_keys)]
                    if body.item_keys
                    else _shown(body.show, body.q, cover_state, kept)
                ),
            )
            .order_by(
                case((cover_state == "missing", 0), else_=1),
                shorter.asc().nulls_first(),
                Album.item_key,
            )
        )
    )
    if not keys:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "No albums to look for.")
    job = await start_job(
        db, conn, "covers", {"item_keys": keys, "show": body.show, "sources": list(sources)}
    )
    return job_out(library_id, job)


@router.put("/{item_key}/keep", status_code=status.HTTP_204_NO_CONTENT)
async def keep(
    library_id: int, item_key: int, body: AlbumCoverKeepIn, db: DbDep, user: UserDep
) -> Response:
    """Mark the cover as fine as it is (or not): kept ones leave the lists to improve."""
    conn = await owner_connection(db, user, library_id)
    album, _ = await _album(db, user, conn, item_key)
    row = await _cover_row(db, album)
    row.kept = body.kept
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
