"""Artwork operations: candidates per source, loading a chosen source, rendering, applying."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
from PIL import Image
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_pictures, round_art
from humpback.artwork import images, sources, text
from humpback.artwork.fetch import FetchError, fetch
from humpback.artwork.folders import FolderError, queue_image, save_to_folder
from humpback.artwork.images import ImageError, Transform
from humpback.artwork.sources import Candidate, SourceError
from humpback.artwork.text import TextLogo
from humpback.config import Settings
from humpback.db.instance import get_fanart_api_key
from humpback.db.models import Artist, ArtistArtwork, ImageSearchCache, Library
from humpback.errors import LibraryError
from humpback.library_client import LibraryClient
from humpback.plex.server import READ_ONLY, AnyClient
from humpback.security.crypto import Signer

SourceKind = Literal["fanart", "search"]
SEARCH_TTL = dt.timedelta(days=30)
TOKEN_MAX_AGE = 24 * 3600
UPLOAD_ID = re.compile(r"^[0-9a-f]{32}$")


class ArtworkError(Exception):
    """Something the user should be told (bad source, unreachable service...)."""


class SourceSpec(BaseModel):
    """The image to start from."""

    kind: Literal["candidate", "upload", "text", "current"]
    token: str | None = None  # candidate: from the candidates list
    upload_id: str | None = None  # upload: from POST /uploads
    text: TextLogo | None = None  # text: a generated logo

    @model_validator(mode="after")
    def _complete(self) -> SourceSpec:
        needed = {"candidate": self.token, "upload": self.upload_id, "text": self.text}
        if self.kind in needed and needed[self.kind] is None:
            raise ValueError(f"a {self.kind} source needs its details")
        if self.upload_id is not None and not UPLOAD_ID.match(self.upload_id):
            raise ValueError("invalid upload id")
        return self


def signer(settings: Settings) -> Signer:
    return Signer(settings.derive_key("artwork-image"))


def sign_ref(settings: Settings, ref: str) -> str:
    return signer(settings).sign(ref)


def unsign_ref(settings: Settings, token: str) -> str:
    ref = signer(settings).unsign(token, max_age=TOKEN_MAX_AGE)
    if ref is None:
        raise ArtworkError("This image link has expired; reload the candidates.")
    return ref


# --- candidates -------------------------------------------------------------------------


async def artist_mbid(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist
) -> str | None:
    """The library's MusicBrainz ID for the artist, else one found on MusicBrainz by name."""
    if artist.mbid:
        return artist.mbid
    row = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
    if row is not None and row.mbid:
        return row.mbid
    # (MusicBrainz is asked one at a time, a second apart: no connection is held meanwhile.)
    await db.commit()
    try:
        found = await sources.musicbrainz_artist_id(
            http, settings.musicbrainz_api_url, artist.title
        )
    except SourceError:
        return None
    if found:
        await _upsert(db, artist, mbid=found)
        await db.commit()
    return found


async def candidates(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    client: AnyClient,
    artist: Artist,
    source: SourceKind,
) -> tuple[list[Candidate], str | None]:
    """Candidate images from one source, and a note to show when there are none."""
    if source == "fanart":
        api_key, _ = await get_fanart_api_key(db, settings)
        if not api_key:
            return [], "fanart.tv isn't set up: an admin can add an API key in Settings."
        mbid = await artist_mbid(db, http, settings, artist)
        if not mbid:
            return [], "This artist has no MusicBrainz ID, so fanart.tv can't be searched."
        try:
            found = await sources.fanart_logos(http, settings.fanart_api_url, api_key, mbid)
        except SourceError as exc:
            raise ArtworkError(str(exc)) from exc
        return found, None if found else "fanart.tv has no logos for this artist yet."
    if not settings.searxng_url:
        return [], "Image search isn't set up on this instance (SEARXNG_URL)."
    query = f"{artist.title} logo"
    return await cached_search(db, http, settings.searxng_url, query), None


async def cached_search(
    db: AsyncSession, http: httpx.AsyncClient, searxng_url: str, query: str, kind: str = "logo"
) -> list[Candidate]:
    key = query.strip().lower() if kind == "logo" else f"{kind}:{query.strip().lower()}"
    cached = await db.get(ImageSearchCache, key)
    # (Headers and covers go by size: a search kept with no sizes read, as before Bing's
    # "1920\u00d71080" was understood, is asked again.)
    sized = kind == "logo" or any(c.get("width") for c in cached.results) if cached else False
    if cached is not None and sized and cached.created_at > dt.datetime.now(dt.UTC) - SEARCH_TTL:
        # (Kept before a site was blocked: it's left out now.)
        return sources.unblocked([Candidate(**c) for c in cached.results])
    try:
        found = await sources.search_images(http, searxng_url, query, kind=kind)
    except SourceError as exc:
        raise ArtworkError(str(exc)) from exc
    await _store(db, key, found)
    return found


async def cached_checked(
    db: AsyncSession,
    http: httpx.AsyncClient,
    searxng_url: str,
    query: str,
    kind: str,
    label: str,
    keep: Callable[[list[Candidate]], Awaitable[list[Candidate]]],
) -> list[Candidate]:
    """A search's results that `keep` lets through (slow: it may download each one), kept
    like the search itself, under `label`. Kept only when some got through (a check that
    failed for a moment isn't remembered)."""
    key = f"{label}:{query.strip().lower()}"
    cached = await db.get(ImageSearchCache, key)
    if cached is not None and cached.created_at > dt.datetime.now(dt.UTC) - SEARCH_TTL:
        return sources.unblocked([Candidate(**c) for c in cached.results])
    kept = await keep(await cached_search(db, http, searxng_url, query, kind=kind))
    if kept:
        await _store(db, key, kept)
    return kept


async def _store(db: AsyncSession, key: str, found: list[Candidate]) -> None:
    stmt = insert(ImageSearchCache).values(query=key, results=[c.__dict__ for c in found])
    stmt = stmt.on_conflict_do_update(
        index_elements=[ImageSearchCache.query],
        set_={"results": stmt.excluded.results, "created_at": dt.datetime.now(dt.UTC)},
    )
    await db.execute(stmt)
    await db.commit()


# --- loading a source ---------------------------------------------------------------------


async def ref_bytes(
    http: httpx.AsyncClient, client: AnyClient, ref: str, size: int = 1000
) -> bytes:
    """The image behind a signed reference: a public URL, or a picture the library keeps."""
    try:
        if ref.startswith("library:"):
            data, _ = await client.photo(ref.removeprefix("library:"), size)
            return data
        data, _ = await fetch(http, ref)
        return data
    except (FetchError, LibraryError) as exc:
        raise ArtworkError(str(exc) or "The image couldn't be downloaded.") from exc


def uploads_dir(settings: Settings) -> Path:
    return settings.data_dir / "uploads"


def save_upload(settings: Settings, data: bytes) -> str:
    """Store an uploaded image (decoded and re-encoded as PNG). Returns its id."""
    try:
        img = images.open_image(data)
    except ImageError as exc:
        raise ArtworkError("That file isn't an image we can read (PNG, JPEG, WebP, GIF).") from exc
    upload_id = uuid.uuid4().hex
    folder = uploads_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{upload_id}.png").write_bytes(images.to_png(img.convert("RGBA")))
    return upload_id


def remove_old_uploads(settings: Settings, older_than: dt.timedelta) -> int:
    folder = uploads_dir(settings)
    if not folder.exists():
        return 0
    cutoff = dt.datetime.now(dt.UTC).timestamp() - older_than.total_seconds()
    removed = 0
    for path in folder.glob("*.png"):
        if path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)
            removed += 1
    return removed


async def load_source(
    http: httpx.AsyncClient,
    settings: Settings,
    client: AnyClient,
    artist: Artist,
    spec: SourceSpec,
) -> Image.Image:
    if spec.kind == "text":
        assert spec.text is not None
        try:
            return await text.draw(http, settings.data_dir / "fonts", spec.text)
        except text.FontError as exc:
            raise ArtworkError(str(exc)) from exc
    if spec.kind == "upload":
        path = uploads_dir(settings) / f"{spec.upload_id}.png"
        if not path.exists():
            raise ArtworkError("The upload has expired; upload the image again.")
        data = path.read_bytes()
    elif spec.kind == "current":
        if not artist.thumb:
            raise ArtworkError("This artist has no picture yet.")
        data = await ref_bytes(http, client, f"library:{artist.thumb}")
    else:
        assert spec.token is not None
        data = await ref_bytes(http, client, unsign_ref(settings, spec.token))
    try:
        return images.open_image(data)
    except ImageError as exc:
        raise ArtworkError("That image couldn't be read.") from exc


async def render(
    http: httpx.AsyncClient,
    settings: Settings,
    client: AnyClient,
    artist: Artist,
    spec: SourceSpec,
    transform: Transform,
) -> bytes:
    img = await load_source(http, settings, client, artist, spec)
    return images.to_jpeg(images.apply_transform(img, transform))


# --- status and applying ------------------------------------------------------------------


async def _upsert(db: AsyncSession, artist: Artist, **values: object) -> None:
    stmt = insert(ArtistArtwork).values(
        library_id=artist.library_id, item_key=artist.item_key, **values
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[ArtistArtwork.library_id, ArtistArtwork.item_key],
        set_={**values, "updated_at": dt.datetime.now(dt.UTC)},
    )
    await db.execute(stmt)


async def set_status(db: AsyncSession, artist: Artist, status: str, user_id: int) -> None:
    await _upsert(db, artist, status=status, updated_by=user_id)
    await db.commit()


def source_name(spec: SourceSpec, settings: Settings) -> tuple[str, str | None]:
    """(source, url) recorded for an applied image."""
    if spec.kind == "text":
        return "text", None
    if spec.kind == "upload":
        return "upload", None
    if spec.kind == "current":
        return "library", None
    ref = unsign_ref(settings, spec.token or "")
    if ref.startswith("library:"):
        return "library", None
    return ("fanart" if "fanart.tv" in ref else "search"), ref


async def apply(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    client: AnyClient,
    artist: Artist,
    spec: SourceSpec,
    transform: Transform,
    user_id: int,
    *,
    in_worker: bool = True,
    fanart_id: str | None = None,
    by_job: bool = False,
) -> Applied:
    """Render the image and make it the artist's picture (and, if set up, save it
    as artist.jpg in the artist's folder). Only the worker writes music folders: called
    from the web app (`in_worker=False`), the image is queued for it (`Applied.folder_queued`)."""
    jpeg = await render(http, settings, client, artist, spec, transform)
    if not isinstance(client, LibraryClient):
        raise ArtworkError(READ_ONLY)
    source, url = source_name(spec, settings)
    recipe: dict[str, Any] = {"transform": transform.model_dump()}
    if spec.text is not None:
        recipe["text"] = spec.text.model_dump()
    if spec.kind == "upload":
        from humpback import artist_art

        # (Kept with the picture made from it: the header's logo can be the same one.)
        recipe[artist_art.ORIGINAL] = await round_art.keep_original(
            settings, uploads_dir(settings) / f"{spec.upload_id}.png"
        )
    if source == "fanart" and url:
        # (fanart.tv's id: what other servers are told, humpback.round_art)
        found = fanart_id or await _fanart_id(db, http, settings, artist, url)
        if found:
            recipe["fanart_id"] = found
    if by_job:
        recipe["by"] = round_art.BY_JOB
    return await keep(
        db,
        settings,
        artist,
        jpeg,
        source=source,
        url=url,
        recipe=recipe,
        status="custom" if spec.kind == "text" else "done",
        user_id=user_id,
        in_worker=in_worker,
    )


async def keep(
    db: AsyncSession,
    settings: Settings,
    artist: Artist,
    jpeg: bytes,
    *,
    source: str,
    url: str | None,
    recipe: dict[str, Any],
    status: str,
    user_id: int | None,
    in_worker: bool,
) -> Applied:
    """Make a picture made in the editor the artist's (locked), with what it was made from,
    kept as a version (humpback.round_art)."""
    # Kept here, nothing is sent anywhere.
    try:
        await own_pictures.choose(db, settings.data_dir, artist, jpeg)
    except own_pictures.NotAPicture as exc:
        raise ArtworkError(str(exc)) from exc
    await round_art.let_go_of_pick(db, artist)
    folder: str | None = None
    folder_error: str | None = None
    queued = False
    server = await db.get(Library, artist.library_id)
    if server is not None and server.folder_save:
        if in_worker:
            folder, folder_error = await _save_folder(db, server, artist, jpeg)
        else:
            queue_image(settings.data_dir, artist.library_id, artist.item_key, jpeg)
            queued = True
    now = dt.datetime.now(dt.UTC)
    await _upsert(
        db,
        artist,
        status=status,
        source=source,
        source_url=url,
        settings=recipe,
        image_sha256=hashlib.sha256(jpeg).hexdigest(),
        applied_at=now,
        updated_by=user_id,
        **(
            {}
            if queued or (folder is None and folder_error is None)
            else {"folder_path": folder, "folder_error": folder_error, "folder_saved_at": now}
        ),
    )
    await round_art.record(db, settings, artist, jpeg, source, url, recipe, user_id)
    await db.commit()
    row = await db.scalar(
        select(ArtistArtwork)
        .where(
            ArtistArtwork.library_id == artist.library_id,
            ArtistArtwork.item_key == artist.item_key,
        )
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return Applied(row, folder, folder_error, queued)


async def _fanart_id(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, url: str
) -> str | None:
    """fanart.tv's id for one of the artist's logos, by its address (None: not found)."""
    api_key, _ = await get_fanart_api_key(db, settings)
    mbid = artist.mbid
    if mbid is None:
        row = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
        mbid = row.mbid if row is not None else None
    if not api_key or not mbid:
        return None
    try:
        logos = await sources.fanart_logos(http, settings.fanart_api_url, api_key, mbid)
    except SourceError:
        return None
    return next((str(c.extra.get("id") or "") or None for c in logos if c.url == url), None)


@dataclass
class Applied:
    artwork: ArtistArtwork
    folder: str | None = None  # where artist.jpg was written
    folder_error: str | None = None  # why it wasn't, when folder saving is on
    folder_queued: bool = False  # handed to the worker to write


async def _save_folder(
    db: AsyncSession, server: Library, artist: Artist, jpeg: bytes
) -> tuple[str | None, str | None]:
    try:
        return str(await save_to_folder(db, server, artist, jpeg)), None
    except FolderError as exc:
        return None, str(exc)
