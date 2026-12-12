"""fanart.tv pictures for the library's artists (Play mode's artist pages): the most liked
background and HD logo, fetched the first time they're asked for and kept under
DATA_DIR/artist-art. Each artist is looked at again after a month (fanart.tv gains images);
one with none is remembered too, so it isn't asked about on every visit.

**A header of the owner's choosing** (the pencil on an artist's page, or Settings → Play →
Artists' headers): any of fanart.tv's backgrounds or logos for the artist, or an upload. A
logo's background has to be see-through (looked at on the picture itself: a PNG can be
opaque). A marker beside the picture says it was chosen, so the monthly look doesn't put the
most liked one back; a chosen background also comes before the library's own picture.

**A header picture's shape.** As wide as the library's own pictures of artists are (1,920
at most) and never taller for its width than those (16:9); it may be shorter. A taller one
(an upload, or one found by the image search) is kept whole beside the one shown
(`.orig`), and the one shown is cut from it.

**Which part shows** (`.focus`): how far down the picture the middle of the header's
usual size is, from 0 (the top) to 1. The page shows that band; a taller size grows from
it equally up and down, and past an edge only the other way. For a picture kept whole, the
one shown is cut round the same spot. Without one, a header shows what it always did
(nearer the top than the middle).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re
import time
from pathlib import Path
from typing import Any, Literal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import discover_art, musicbrainz
from humpback.artwork import images
from humpback.artwork import service as artwork
from humpback.artwork.fetch import FetchError, fetch
from humpback.artwork.images import ImageError
from humpback.artwork.sources import Candidate, SourceError
from humpback.config import Settings
from humpback.db.instance import get_fanart_api_key
from humpback.db.models import Artist

log = logging.getLogger(__name__)

Kind = Literal["background", "logo"]
# fanart.tv's kinds for each (the first that has one), and the size kept (a box).
FANART: dict[Kind, tuple[tuple[str, ...], int]] = {
    "background": (("artistbackground",), 1920),
    "logo": (("hdmusiclogo", "musiclogo"), 800),
}
LOOK_AGAIN = dt.timedelta(days=30)
MAX_BYTES = 15 * 1024 * 1024
WIDE = 16 / 9  # a header picture is never taller for its width than this
DEFAULT_SPOT = 0.3  # with no part chosen: how far the slack is from the top (as the page shows it)
FOUND = "search"  # (in the marker: one found by the image search)
CHOICES = 24  # of an artist's pictures of one kind looked at, the most liked first
PREVIEW = 400
UPLOADED = "upload"
PICTURE_ID = re.compile(r"^\d{1,12}$")
_locks: dict[str, asyncio.Lock] = {}


class NoChoice(Exception):
    """A picture can't be chosen or shown: why, for the person."""


def folder(settings: Settings) -> Path:
    return settings.data_dir / "artist-art"


def path(settings: Settings, mbid: str, kind: Kind) -> Path:
    return folder(settings) / f"{mbid}-{kind}.img"


def _checked(settings: Settings, mbid: str) -> Path:
    return folder(settings) / f"{mbid}.checked"


def _chosen(settings: Settings, mbid: str, kind: Kind) -> Path:
    return folder(settings) / f"{mbid}-{kind}.chosen"


def _original(settings: Settings, mbid: str) -> Path:
    """A header picture taller than a header's may be, whole: the one shown is cut from it."""
    return folder(settings) / f"{mbid}-background.orig"


def _focus(settings: Settings, mbid: str) -> Path:
    return folder(settings) / f"{mbid}-background.focus"


def _preview(settings: Settings, mbid: str, kind: Kind, picture_id: str) -> Path:
    return folder(settings) / f"{mbid}-{kind}-{picture_id}.img"


def chosen(settings: Settings, mbid: str | None, kind: Kind) -> bool:
    """Whether the owner chose this picture for the artist (nothing is fetched)."""
    return bool(
        mbid
        and musicbrainz.MBID.fullmatch(mbid)
        and _chosen(settings, mbid, kind).is_file()
        and path(settings, mbid, kind).is_file()
    )


def version(settings: Settings, mbid: str | None) -> int:
    """A number that changes when either of the artist's header pictures does (when they
    were last written): for a picture's address, so a browser doesn't show the old one."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return 0
    latest = 0.0
    files = [_focus(settings, mbid)]
    for kind in FANART:
        files += [path(settings, mbid, kind), _chosen(settings, mbid, kind)]
    for file in files:
        try:
            latest = max(latest, file.stat().st_mtime)
        except OSError:
            pass
    return int(latest * 1000)


def see_through(data: bytes) -> bool:
    """Whether a picture has a see-through background: some of it really is transparent
    (a PNG may be opaque all over). ImageError when it isn't a picture."""
    img = images.open_image(data)
    if img.mode not in ("RGBA", "LA", "PA") and "transparency" not in img.info:
        return False
    lowest = img.convert("RGBA").getchannel("A").getextrema()[0]
    return isinstance(lowest, (int, float)) and lowest < 255


def _fresh(marker: Path) -> bool:
    try:
        return time.time() - marker.stat().st_mtime < LOOK_AGAIN.total_seconds()
    except OSError:
        return False


def known(settings: Settings, mbid: str | None) -> dict[Kind, bool] | None:
    """What fanart.tv has for the artist, from what's been fetched already (None: it hasn't
    been asked yet, or not lately): nothing is fetched here."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid) or not _fresh(_checked(settings, mbid)):
        return None
    return {kind: path(settings, mbid, kind).is_file() for kind in FANART}


async def picture(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, kind: Kind
) -> bytes | None:
    """The artist's background or logo from fanart.tv (None: no API key, no MusicBrainz ID,
    or fanart.tv has none)."""
    api_key, _ = await get_fanart_api_key(db, settings)
    if not api_key:
        return None
    mbid = await artwork.artist_mbid(db, http, settings, artist)
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None
    async with _locks.setdefault(mbid, asyncio.Lock()):
        if not _fresh(_checked(settings, mbid)):
            await _look_up(http, settings, api_key, mbid)
    try:
        return await asyncio.to_thread(path(settings, mbid, kind).read_bytes)
    except OSError:
        return None


async def _look_up(http: httpx.AsyncClient, settings: Settings, api_key: str, mbid: str) -> None:
    try:
        data = await discover_art.fanart_data(http, settings, api_key, mbid)
    except SourceError as exc:
        log.info("fanart.tv for %s: %s", mbid, exc)
        return  # (not remembered: asked again next time)
    for kind, (fanart_kinds, box) in FANART.items():
        target = path(settings, mbid, kind)
        if _chosen(settings, mbid, kind).is_file() and target.is_file():
            continue  # (the owner chose one: it stays)
        url = discover_art.best(data, fanart_kinds)
        if not url:
            target.unlink(missing_ok=True)
            continue
        try:
            raw, _ = await fetch(http, url, max_bytes=MAX_BYTES)
            body, _ = await asyncio.to_thread(images.thumbnail, raw, box)
        except FetchError, ImageError:
            continue
        await asyncio.to_thread(discover_art.save, target, body)
    await asyncio.to_thread(discover_art.save, _checked(settings, mbid), b"")


# --- a header of the owner's choosing ----------------------------------------------------------

WHAT: dict[Kind, str] = {"background": "header picture", "logo": "logo"}


async def _mbid(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist
) -> str:
    mbid = await artwork.artist_mbid(db, http, settings, artist)
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        raise NoChoice(
            "This artist has no MusicBrainz ID, so there's nowhere to keep a picture for it."
        )
    return mbid


def _listed(data: dict[str, Any], kind: Kind) -> list[dict[str, Any]]:
    """fanart.tv's pictures of a kind for an artist: HD logos first, each sort by likes."""
    out: list[dict[str, Any]] = []
    for fanart_kind in FANART[kind][0]:
        items = [
            {"id": str(i.get("id", "")), "url": str(i["url"]), "likes": int(i.get("likes") or 0)}
            for i in data.get(fanart_kind) or []
            if isinstance(i, dict) and str(i.get("url", "")).startswith("https://")
        ]
        out += sorted(
            (i for i in items if PICTURE_ID.fullmatch(str(i["id"]))), key=lambda i: -int(i["likes"])
        )
    return out[:CHOICES]


async def choices(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, kind: Kind
) -> tuple[list[dict[str, Any]], str | None]:
    """fanart.tv's pictures of a kind for the artist (`id`, `likes`; logos only with a
    see-through background), and which is chosen (an id, UPLOADED, or None: the most liked,
    by itself). Each is fetched once to look at, and a small copy kept to show. NoChoice: why
    there are none to choose from."""
    api_key, _ = await get_fanart_api_key(db, settings)
    mbid = await _mbid(db, http, settings, artist)
    listed: list[dict[str, Any]] = []
    if api_key:
        try:
            listed = _listed(await discover_art.fanart_data(http, settings, api_key, mbid), kind)
        except SourceError as exc:
            raise NoChoice(str(exc)) from exc
    gate = asyncio.Semaphore(4)

    async def look(item: dict[str, Any]) -> bool:
        kept = _preview(settings, mbid, kind, item["id"])
        if not kept.is_file():
            async with gate:
                try:
                    raw, _ = await fetch(http, item["url"], max_bytes=MAX_BYTES)
                    fits = kind != "logo" or await asyncio.to_thread(see_through, raw)
                    small = (await asyncio.to_thread(images.thumbnail, raw, PREVIEW))[0]
                except FetchError, ImageError:
                    return False  # (looked at again next time)
            # (An empty file: looked at, and no good as a logo.)
            await asyncio.to_thread(discover_art.save, kept, small if fits else b"")
        return kept.stat().st_size > 0

    shown = await asyncio.gather(*(look(item) for item in listed))
    which: str | None = None
    try:
        marker = _chosen(settings, mbid, kind)
        which = (await asyncio.to_thread(marker.read_text)).strip() or None
    except OSError:
        pass
    return (
        [{"id": i["id"], "likes": i["likes"]} for i, ok in zip(listed, shown, strict=True) if ok],
        which,
    )


async def preview(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    picture_id: str,
) -> bytes | None:
    """The small copy of one of the artist's pictures (None: not one that was listed)."""
    if not PICTURE_ID.fullmatch(picture_id):
        return None
    try:
        mbid = await _mbid(db, http, settings, artist)
        kept = _preview(settings, mbid, kind, picture_id)
        return await asyncio.to_thread(kept.read_bytes) or None
    except NoChoice, OSError:
        return None


def window(width: int, height: int, spot: float | None) -> tuple[int, int]:
    """Where a header picture is cut from one too tall for its width: (top, height) of the
    part kept. Round `spot` (how far down, 0 to 1) as far as the edges allow; with none,
    nearer the top than the middle."""
    kept = min(height, round(width / WIDE))
    slack = height - kept
    if spot is None:
        return round(slack * DEFAULT_SPOT), kept
    return min(max(round(spot * height - kept / 2), 0), slack), kept


def _cut(whole: bytes, spot: float | None) -> bytes:
    img = images.open_image(whole)
    top, kept = window(img.width, img.height, spot)
    return images.to_jpeg(img.convert("RGB").crop((0, top, img.width, top + kept)), quality=88)


def _too_tall(body: bytes) -> bool:
    img = images.open_image(body)
    return img.height > round(img.width / WIDE) + 2


def spot_of(settings: Settings, mbid: str | None) -> tuple[float | None, float | None]:
    """Which part of the artist's header picture shows: on the picture as it's shown, and
    on the whole picture it was cut from (the same, when it wasn't cut). (None, None): not
    chosen. Nothing is fetched."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None, None
    try:
        spot = min(max(float(_focus(settings, mbid).read_text().strip()), 0.0), 1.0)
    except OSError, ValueError:
        return None, None
    try:
        whole = images.open_image(_original(settings, mbid).read_bytes())
    except OSError, ImageError:
        return spot, spot
    top, kept = window(whole.width, whole.height, spot)
    return min(max((spot * whole.height - top) / kept, 0.0), 1.0), spot


async def _keep(settings: Settings, mbid: str, kind: Kind, raw: bytes, which: str) -> None:
    whole: bytes | None = None
    try:
        if kind == "logo" and not await asyncio.to_thread(see_through, raw):
            raise NoChoice("That picture's background isn't see-through, so it can't be a logo.")
        body, _ = await asyncio.to_thread(images.thumbnail, raw, FANART[kind][1])
        if kind == "background" and await asyncio.to_thread(_too_tall, body):
            # Taller than a header's picture may be: kept whole, and the one shown cut from it.
            whole, body = body, await asyncio.to_thread(_cut, body, None)
    except ImageError as exc:
        raise NoChoice("That isn't a picture Humpback can read.") from exc
    if kind == "background":
        # (Another picture: the part chosen of the last one says nothing about this one.)
        await asyncio.to_thread(_focus(settings, mbid).unlink, missing_ok=True)
        if whole is None:
            await asyncio.to_thread(_original(settings, mbid).unlink, missing_ok=True)
        else:
            await asyncio.to_thread(discover_art.save, _original(settings, mbid), whole)
    await asyncio.to_thread(discover_art.save, path(settings, mbid, kind), body)
    await asyncio.to_thread(discover_art.save, _chosen(settings, mbid, kind), which.encode())


async def set_spot(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    spot: float | None,
) -> None:
    """Choose which part of the artist's header picture shows (None: as it was by itself).
    A picture kept whole is cut again round it. NoChoice when the artist can't have one."""
    mbid = await _mbid(db, http, settings, artist)
    marker = _focus(settings, mbid)
    if spot is None:
        await asyncio.to_thread(marker.unlink, missing_ok=True)
    else:
        spot = min(max(spot, 0.0), 1.0)
        await asyncio.to_thread(discover_art.save, marker, f"{spot:.4f}".encode())
    try:
        whole = await asyncio.to_thread(_original(settings, mbid).read_bytes)
    except OSError:
        return
    try:
        body = await asyncio.to_thread(_cut, whole, spot)
    except ImageError:
        return
    await asyncio.to_thread(discover_art.save, path(settings, mbid, "background"), body)


async def whole_picture(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist
) -> bytes | None:
    """The artist's header picture before any cutting: for choosing which part shows."""
    try:
        mbid = await _mbid(db, http, settings, artist)
    except NoChoice:
        return None
    try:
        return await asyncio.to_thread(_original(settings, mbid).read_bytes)
    except OSError:
        return await picture(db, http, settings, artist, "background")


async def found_by_search(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist
) -> tuple[list[Candidate], str | None]:
    """Pictures of the artist from the image search, wide and big ones first, and a note
    when there's nothing to search with."""
    if not settings.searxng_url:
        return [], "Image search isn't set up on this instance (SEARXNG_URL)."
    try:
        found = await artwork.cached_search(
            db, http, settings.searxng_url, f"{artist.title} band", kind="header"
        )
    except artwork.ArtworkError as exc:
        raise NoChoice(str(exc)) from exc
    return found, None if found else "The image search found nothing for this artist."


async def choose_found(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, token: str
) -> None:
    """Make a picture the image search found the artist's header picture. NoChoice when it
    can't be."""
    mbid = await _mbid(db, http, settings, artist)
    try:
        ref = artwork.unsign_ref(settings, token)
        if not ref.startswith(("http://", "https://")):
            raise NoChoice("That isn't a picture from the search.")
        raw, _ = await fetch(http, ref, max_bytes=MAX_BYTES)
    except (artwork.ArtworkError, FetchError) as exc:
        raise NoChoice(str(exc) or "The picture couldn't be fetched.") from exc
    await _keep(settings, mbid, "background", raw, FOUND)


async def choose(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    picture_id: str,
) -> None:
    """Make one of fanart.tv's pictures the artist's. NoChoice when it can't be."""
    api_key, _ = await get_fanart_api_key(db, settings)
    mbid = await _mbid(db, http, settings, artist)
    if not api_key:
        raise NoChoice("fanart.tv isn't set up.")
    try:
        listed = _listed(await discover_art.fanart_data(http, settings, api_key, mbid), kind)
        url = next((i["url"] for i in listed if i["id"] == picture_id), None)
        if url is None:
            raise NoChoice(f"fanart.tv has no such {WHAT[kind]} for this artist.")
        raw, _ = await fetch(http, url, max_bytes=MAX_BYTES)
    except (SourceError, FetchError) as exc:
        raise NoChoice(f"The {WHAT[kind]} couldn't be fetched from fanart.tv.") from exc
    await _keep(settings, mbid, kind, raw, picture_id)


async def upload(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    raw: bytes,
) -> None:
    """Make an uploaded picture the artist's. NoChoice when it won't do (a logo that isn't
    see-through)."""
    await _keep(settings, await _mbid(db, http, settings, artist), kind, raw, UPLOADED)


async def unchoose(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, kind: Kind
) -> None:
    """Back to fanart.tv's most liked (looked up again the next time it's asked for)."""
    mbid = await _mbid(db, http, settings, artist)
    gone = [_chosen(settings, mbid, kind), _checked(settings, mbid)]
    if kind == "background":
        gone += [_original(settings, mbid), _focus(settings, mbid)]
    for file in gone:
        await asyncio.to_thread(file.unlink, missing_ok=True)
