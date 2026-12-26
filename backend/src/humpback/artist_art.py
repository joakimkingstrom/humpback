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
(nearer the top than the middle). It can also be zoomed into (as long as what's left is
at least 1,000 wide) and moved sideways: `.focus` then holds the zoom and how far across
the middle is too, and the one shown is cut from the whole picture, which every chosen
picture is kept as (3,840 at most).

**Picked by itself.** Where nobody here chose, the library's setting picks
(`own_library.picture_pick`): the most popular (the one most chosen on other servers,
`artist_picture_counts`, then fanart.tv's most liked), a random one of the five most popular,
or any of fanart.tv's, the last two each time the page opens. A popular header picture shows
the middle of the parts the servers that chose it showed. The monthly look keeps fanart.tv's
list (`.list`); a picture picked at random is kept once fetched (`.pick`).

**Versions.** Nothing chosen is lost: every picture and logo chosen here is kept as a version
(`artist_picture_versions`), with which part showed, and any of them can be used again. A
chosen one is *locked*: it stays until unlocked (`unchoose`), which gives the artist back to
what's picked by itself. The last ten versions of each, and any from the last 90 days, keep
their whole picture (`versions/<sha256>.img`); older ones keep where they came from, so one
of fanart.tv's can be fetched again.
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import hashlib
import io
import json
import logging
import random
import re
import time
import uuid
from pathlib import Path
from typing import Any, Literal

import httpx
from PIL import Image
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import discover_art, musicbrainz
from humpback.artwork import images
from humpback.artwork import service as artwork
from humpback.artwork.fetch import FetchError, fetch
from humpback.artwork.images import ImageError, LogoAdjust
from humpback.artwork.sources import Candidate, SourceError
from humpback.artwork.text import TextLogo
from humpback.config import Settings
from humpback.db.instance import get_fanart_api_key
from humpback.db.models import Artist, ArtistPictureCount, ArtistPictureVersion, User

log = logging.getLogger(__name__)

Kind = Literal["background", "logo"]
Pick = Literal["popular", "random", "shuffle"]
POPULAR = 5  # the most popular, that "random popular" picks from
# fanart.tv's kinds for each (the first that has one), and the size kept (a box).
FANART: dict[Kind, tuple[tuple[str, ...], int]] = {
    "background": (("artistbackground",), 1920),
    "logo": (("hdmusiclogo", "musiclogo"), 800),
}
LOOK_AGAIN = dt.timedelta(days=30)
# (For the IDs of artists without a MusicBrainz ID: see `stand_in`.)
STAND_IN = uuid.UUID("6f0c2a54-8f0e-5d1b-9a47-3b1f5c0d7e21")
MAX_BYTES = 15 * 1024 * 1024
WIDE = 16 / 9  # a header picture is never taller for its width than this
MIN_WIDTH = 1000  # a header picture is at least this wide: found ones, and when zoomed in
WHOLE_BOX = 3840  # the size a chosen picture is kept whole at (room to zoom in)
ADOPTED = "kept"  # (in the marker: the picture the header had by itself, kept to zoom into)
DEFAULT_SPOT = 0.3  # with no part chosen: how far the slack is from the top (as the page shows it)
FOUND = "search"  # (in the marker: one found by the image search)
CHOICES = 24  # of an artist's pictures of one kind looked at, the most liked first
PREVIEW = 400
UPLOADED = "upload"
TEXT = "text"  # (in the marker: a text logo made here)
PICTURE_ID = re.compile(r"^\d{1,12}$")
VERSIONS_KEPT = 10  # an artist's last versions of each kind that keep their whole picture
VERSIONS_DAYS = 90  # and those younger than this
VERSIONS_LISTED = 30
# (In a round picture's recipe: the upload it was made from, kept as a version's file is.)
ORIGINAL = "original"
# A picture and then the part of it that shows, saved one after the other: one version.
TOGETHER = dt.timedelta(minutes=2)
_locks: dict[str, asyncio.Lock] = {}


class NoChoice(Exception):
    """A picture can't be chosen or shown: why, for the person."""


def folder(settings: Settings) -> Path:
    return settings.data_dir / "artist-art"


def path(settings: Settings, mbid: str, kind: Kind) -> Path:
    return musicbrainz.file_in(folder(settings), mbid, f"-{kind}.img")


def _checked(settings: Settings, mbid: str) -> Path:
    return musicbrainz.file_in(folder(settings), mbid, ".checked")


def _chosen(settings: Settings, mbid: str, kind: Kind) -> Path:
    return musicbrainz.file_in(folder(settings), mbid, f"-{kind}.chosen")


def _original(settings: Settings, mbid: str) -> Path:
    """A header picture taller than a header's may be, whole: the one shown is cut from it."""
    return musicbrainz.file_in(folder(settings), mbid, "-background.orig")


def _focus(settings: Settings, mbid: str) -> Path:
    return musicbrainz.file_in(folder(settings), mbid, "-background.focus")


def _taken(settings: Settings, mbid: str) -> Path:
    """The part shown of a header picture nobody here chose, as other servers' people showed
    it: the picture's id, how far down the picture as it's kept its middle is (0 to 1), and
    whether it was cut round it (1: zoomed into) or kept whole (0)."""
    return musicbrainz.file_in(folder(settings), mbid, "-background.taken")


def _taken_spot(settings: Settings, mbid: str) -> tuple[str, float, bool] | None:
    try:
        words = _taken(settings, mbid).read_text().split()
        cut = len(words) > 2 and words[2] == "1"
        return words[0], min(max(float(words[1]), 0.0), 1.0), cut
    except OSError, ValueError, IndexError:
        return None


def _shown_id(settings: Settings, mbid: str, kind: Kind) -> str | None:
    """Which of fanart.tv's pictures the header shows where nobody here chose (nothing is
    fetched; None: not known)."""
    try:
        listed = json.loads(_list(settings, mbid, kind).read_text())
    except OSError, ValueError:
        return None
    if not isinstance(listed, list):
        return None
    return shown(settings, mbid, kind, [i for i in listed if isinstance(i, dict) and "id" in i])


def _preview(settings: Settings, mbid: str, kind: Kind, picture_id: str) -> Path:
    return musicbrainz.file_in(folder(settings), mbid, f"-{kind}-{picture_id}.img")


def _list(settings: Settings, mbid: str, kind: Kind) -> Path:
    """fanart.tv's pictures of a kind for the artist, most popular first, from the monthly look."""
    return musicbrainz.file_in(folder(settings), mbid, f"-{kind}.list")


def _pick(settings: Settings, mbid: str, kind: Kind, picture_id: str) -> Path:
    """One of them as a header shows it: picked at random, kept once fetched."""
    return musicbrainz.file_in(folder(settings), mbid, f"-{kind}-{picture_id}.pick")


Counted = dict[str, tuple[int, dict[str, Any] | None]]


async def counted(db: AsyncSession, mbid: str, kind: str) -> Counted:
    """How many other servers chose each of fanart.tv's pictures of this kind for the
    artist, by its id, with the middle of the parts they showed."""
    rows = await db.scalars(
        select(ArtistPictureCount).where(
            ArtistPictureCount.mbid == mbid, ArtistPictureCount.kind == kind
        )
    )
    return {r.picture_id: (r.servers, r.view) for r in rows}


def ranked(listed: list[dict[str, Any]], counts: Counted) -> list[dict[str, Any]]:
    """fanart.tv's pictures, the most popular first: the most chosen on other servers, then
    (as fanart.tv lists them) the most liked."""
    return sorted(listed, key=lambda i: -counts.get(str(i["id"]), (0, None))[0])


async def _shown(
    http: httpx.AsyncClient, url: str, kind: Kind, view: dict[str, Any] | None
) -> tuple[bytes, float | None, bool]:
    """One of fanart.tv's pictures as a header shows it, and where the middle of the part
    chosen is on it (None: no part), and whether it was cut: zoomed into, it's cut round that
    part; only moved, it's kept whole, as here. FetchError, ImageError."""
    raw, _ = await fetch(http, url, max_bytes=MAX_BYTES)
    return await _shown_at(raw, kind, view)


async def _shown_from(raw: bytes, kind: Kind, view: dict[str, Any] | None) -> bytes:
    return (await _shown_at(raw, kind, view))[0]


async def _shown_at(
    raw: bytes, kind: Kind, view: dict[str, Any] | None
) -> tuple[bytes, float | None, bool]:
    box = FANART[kind][1]
    if kind != "background" or not view:
        return (await asyncio.to_thread(images.thumbnail, raw, box))[0], None, False
    whole, _ = await asyncio.to_thread(images.thumbnail, raw, WHOLE_BOX)
    zoom = min(float(view.get("zoom") or 1.0), most_zoom(await asyncio.to_thread(_width, whole)))
    spot = None if view.get("spot") is None else min(max(float(view["spot"]), 0.0), 1.0)
    across = float(view.get("across", 0.5) or 0.0)
    if zoom <= 1:
        return (await asyncio.to_thread(images.thumbnail, whole, box))[0], spot, False
    body = await asyncio.to_thread(_cut, whole, spot, zoom, across)
    if spot is None:
        return body, None, True
    img = await asyncio.to_thread(images.open_image, whole)
    _, top, _, kept = window(img.width, img.height, spot, zoom, across)
    return body, min(max((spot * img.height - top) / kept, 0.0), 1.0), True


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
        files.append(_picked(settings, mbid, kind))  # (one picked at random)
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
    """Which header pictures the artist has, from what's been fetched or chosen already
    (None: fanart.tv hasn't been asked yet, or not lately, and nothing is chosen): nothing is
    fetched here."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None
    # (What the owner chose is known whether or not fanart.tv has been asked lately.)
    if not _fresh(_checked(settings, mbid)) and not any(chosen(settings, mbid, k) for k in FANART):
        return None
    return {kind: path(settings, mbid, kind).is_file() for kind in FANART}


async def picture(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, kind: Kind
) -> bytes | None:
    """The artist's background or logo: the one chosen for it, else fanart.tv's most liked
    (None: neither; fanart.tv is asked only with an API key and a MusicBrainz ID)."""
    from humpback import own_library

    api_key, _ = await get_fanart_api_key(db, settings)
    mbid = await _mbid(db, http, settings, artist)
    real = bool(api_key) and mbid != stand_in(artist)
    counts = {k: await counted(db, mbid, k) for k in FANART} if real else {}
    pick = await own_library.picture_pick(db) if real else "popular"
    every = own_library.SHUFFLES[await own_library.shuffle_every(db)]
    again = await own_library.picked_again(db)
    # Nothing of the database is held from here on: fanart.tv can take ten seconds to answer,
    # and artists stepped through one after another would otherwise use up every connection
    # (and everything else on the page would wait for one).
    await db.commit()
    if real and api_key:
        async with _locks.setdefault(mbid, asyncio.Lock()):
            if not _fresh(_checked(settings, mbid)):
                await _look_up(http, settings, api_key, mbid, counts)
        if pick != "popular" and not chosen(settings, mbid, kind):
            body = await _at_random(http, settings, mbid, kind, pick, every, again)
            if body is not None:
                return body
    try:
        return await asyncio.to_thread(path(settings, mbid, kind).read_bytes)
    except OSError:
        return None


async def _look_up(
    http: httpx.AsyncClient,
    settings: Settings,
    api_key: str,
    mbid: str,
    counts: dict[Kind, Counted] | None = None,
) -> None:
    """Ask fanart.tv about the artist: its pictures of each kind are kept as a list, most
    popular first, and the most popular is what the header has where nobody chose."""
    try:
        data = await discover_art.fanart_data(http, settings, api_key, mbid)
    except SourceError as exc:
        log.info("fanart.tv for %s: %s", mbid, exc)
        return  # (not remembered: asked again next time)
    for kind, (fanart_kinds, _box) in FANART.items():
        kinds_counts = (counts or {}).get(kind, {})
        listed = ranked(_listed(data, kind), kinds_counts)
        await asyncio.to_thread(
            discover_art.save,
            _list(settings, mbid, kind),
            json.dumps([{"id": i["id"], "url": i["url"]} for i in listed]).encode(),
        )
        target = path(settings, mbid, kind)
        if _chosen(settings, mbid, kind).is_file() and target.is_file():
            continue  # (the owner chose one: it stays)
        top = listed[0] if listed else None
        url = top["url"] if top else discover_art.best(data, fanart_kinds)
        if not url:
            target.unlink(missing_ok=True)
            continue
        view = kinds_counts.get(str(top["id"]), (0, None))[1] if top else None
        if kind == "background" and _focus(settings, mbid).is_file():
            # (The part someone here showed goes before the others', on the picture it was
            # shown on: one cut round theirs stays cut the same way.)
            taken = _taken_spot(settings, mbid)
            if not (taken and top and taken[0] == str(top["id"]) and taken[2] and view):
                view = None
        try:
            body, spot, cut = await _shown(http, url, kind, view)
        except FetchError, ImageError:
            continue
        await asyncio.to_thread(discover_art.save, target, body)
        if kind == "background":
            if top is not None and spot is not None:
                note = f"{top['id']} {spot:.4f} {int(cut)}".encode()
                await asyncio.to_thread(discover_art.save, _taken(settings, mbid), note)
            else:
                await asyncio.to_thread(_taken(settings, mbid).unlink, missing_ok=True)
    await asyncio.to_thread(discover_art.save, _checked(settings, mbid), b"")


def _picked(settings: Settings, mbid: str, kind: Kind) -> Path:
    """Which picture was picked at random for the artist, and how (`{"id", "pick"}`); when
    it was is the file's time."""
    return musicbrainz.file_in(folder(settings), mbid, f"-{kind}.picked")


def _still(
    settings: Settings,
    mbid: str,
    kind: Kind,
    pick: str,
    every: dt.timedelta | None,
    again: dt.datetime | None,
) -> str | None:
    """The picture picked at random before, while it's still to be kept: under random
    popular until it's picked again, under shuffle until its time is up."""
    file = _picked(settings, mbid, kind)
    try:
        said = json.loads(file.read_text())
        at = dt.datetime.fromtimestamp(file.stat().st_mtime, dt.UTC)
    except OSError, ValueError:
        return None
    if not isinstance(said, dict) or said.get("pick") != pick:
        return None
    if again is not None and at < again:
        return None
    if pick == "shuffle" and (every is None or dt.datetime.now(dt.UTC) - at >= every):
        return None
    pid = str(said.get("id"))
    return pid if PICTURE_ID.fullmatch(pid) else None


def shown(
    settings: Settings, mbid: str | None, kind: Kind, found: list[dict[str, Any]]
) -> str | None:
    """Which of fanart.tv's pictures shows where nobody chose: the one last picked at random
    (random popular, shuffle), else the most popular."""
    ids = [str(one["id"]) for one in found]
    if mbid:
        try:
            said = json.loads(_picked(settings, mbid, kind).read_text())
        except OSError, ValueError:
            said = None
        if isinstance(said, dict) and str(said.get("id")) in ids:
            return str(said["id"])
    return ids[0] if ids else None


async def pick_again(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist
) -> None:
    """The artist's header picture and logo picked at random are picked again the next time
    they show."""
    mbid = await _mbid(db, http, settings, artist)
    for kind in FANART:
        await asyncio.to_thread(_picked(settings, mbid, kind).unlink, missing_ok=True)


async def _at_random(
    http: httpx.AsyncClient,
    settings: Settings,
    mbid: str,
    kind: Kind,
    pick: str,
    every: dt.timedelta | None = None,
    again: dt.datetime | None = None,
) -> bytes | None:
    """A picture picked at random: of the most popular (`random`), kept until it's picked
    again; or of all fanart.tv's (`shuffle`), kept as long as `every` says (None: picked
    again each time). None: none to pick from (the most popular is shown)."""
    try:
        listed = json.loads(await asyncio.to_thread(_list(settings, mbid, kind).read_text))
    except OSError, ValueError:
        return None
    pool = [i for i in listed if isinstance(i, dict) and PICTURE_ID.fullmatch(str(i.get("id")))]
    kept = _still(settings, mbid, kind, pick, every, again)
    # (The one kept, while fanart.tv still has it, whether or not it's still among the five.)
    before = [i for i in pool if str(i["id"]) == kept]
    if pick == "random":
        pool = pool[:POPULAR]
    random.shuffle(pool)
    for n, one in enumerate([*before, *pool[:3]]):
        file = _pick(settings, mbid, kind, str(one["id"]))
        try:
            body = await asyncio.to_thread(file.read_bytes)
        except OSError:
            try:
                raw, _ = await fetch(http, str(one["url"]), max_bytes=MAX_BYTES)
                fits = kind != "logo" or await asyncio.to_thread(see_through, raw)
                body = await _shown_from(raw, kind, None) if fits else b""
            except FetchError, ImageError:
                continue
            # (An empty file: no good as a logo.)
            await asyncio.to_thread(discover_art.save, file, body)
        if body:
            if n >= len(before):  # (a new pick: from now)
                note = json.dumps({"id": str(one["id"]), "pick": pick}).encode()
                await asyncio.to_thread(discover_art.save, _picked(settings, mbid, kind), note)
            return body
    return None


# --- a header of the owner's choosing ----------------------------------------------------------

WHAT: dict[Kind, str] = {"background": "header picture", "logo": "logo"}


def stand_in(artist: Artist) -> str:
    """What an artist without a MusicBrainz ID has its pictures kept under: an ID of this
    library's own, made from the artist's place in it. fanart.tv is never asked about it."""
    return str(uuid.uuid5(STAND_IN, f"{artist.library_id}:{artist.item_key}"))


def key_of(artist: Artist, mbid: str | None) -> str:
    """What the artist's pictures are kept under: its MusicBrainz ID, else its stand-in."""
    return mbid if mbid and musicbrainz.MBID.fullmatch(mbid) else stand_in(artist)


def _move_over(settings: Settings, artist: Artist, mbid: str) -> None:
    """An artist that had no MusicBrainz ID has one now: what was chosen for it comes along."""
    old = stand_in(artist)
    for file in folder(settings).glob(f"{old}*"):
        target = file.with_name(mbid + file.name[len(old) :])
        if target.exists():
            file.unlink(missing_ok=True)
        else:
            file.replace(target)


async def _mbid(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist
) -> str:
    """What the artist's pictures are kept under (see `key_of`)."""
    mbid = await artwork.artist_mbid(db, http, settings, artist)
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return stand_in(artist)
    if any(_chosen(settings, stand_in(artist), kind).is_file() for kind in FANART):
        await asyncio.to_thread(_move_over, settings, artist, mbid)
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
    """fanart.tv's pictures of a kind for the artist, the most popular first (`id`, `likes`,
    `servers`: how many other servers chose it; logos only with a see-through background),
    and which is chosen (an id, UPLOADED, or None: the most liked,
    by itself). Each is fetched once to look at, and a small copy kept to show. NoChoice: why
    there are none to choose from."""
    api_key, _ = await get_fanart_api_key(db, settings)
    mbid = await _mbid(db, http, settings, artist)
    listed: list[dict[str, Any]] = []
    if api_key and mbid != stand_in(artist):
        try:
            listed = _listed(await discover_art.fanart_data(http, settings, api_key, mbid), kind)
        except SourceError as exc:
            raise NoChoice(str(exc)) from exc
    counts = await counted(db, mbid, kind)
    listed = ranked(listed, counts)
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
        [
            {"id": i["id"], "likes": i["likes"], "servers": counts.get(i["id"], (0, None))[0]}
            for i, ok in zip(listed, shown, strict=True)
            if ok
        ],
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


def window(
    width: int, height: int, spot: float | None, zoom: float = 1.0, across: float = 0.5
) -> tuple[int, int, int, int]:
    """Where a header picture is cut from the whole one: (left, top, width, height) of the
    part kept. `zoom` times closer (so that much narrower), round `across` and `spot` (how
    far across and down, 0 to 1) as far as the edges allow, and never taller for its width
    than a header's picture may be. With no spot: nearer the top than the middle."""
    wide = min(width, max(1, round(width / max(zoom, 1.0))))
    left = min(max(round(across * width - wide / 2), 0), width - wide)
    kept = min(height, round(wide / WIDE))
    slack = height - kept
    if spot is None:
        return left, round(slack * DEFAULT_SPOT), wide, kept
    return left, min(max(round(spot * height - kept / 2), 0), slack), wide, kept


def _cut(whole: bytes, spot: float | None, zoom: float = 1.0, across: float = 0.5) -> bytes:
    img = images.open_image(whole)
    left, top, wide, kept = window(img.width, img.height, spot, zoom, across)
    part = img.convert("RGB").crop((left, top, left + wide, top + kept))
    box = FANART["background"][1]
    part.thumbnail((box, box))
    return images.to_jpeg(part, quality=88)


def view_of(settings: Settings, mbid: str | None) -> tuple[float | None, float, float]:
    """What's chosen of the artist's header picture, on the whole picture: which part shows
    (None: not chosen), how far it's zoomed in (1: not) and how far across its middle is."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None, 1.0, 0.5
    try:
        words = _focus(settings, mbid).read_text().split()
        spot = None if words[0] == "-" else min(max(float(words[0]), 0.0), 1.0)
        zoom = max(float(words[1]), 1.0) if len(words) > 1 else 1.0
        across = min(max(float(words[2]), 0.0), 1.0) if len(words) > 2 else 0.5
    except OSError, ValueError, IndexError:
        return None, 1.0, 0.5
    return spot, zoom, across


def spot_of(settings: Settings, mbid: str | None) -> tuple[float | None, float | None]:
    """Which part of the artist's header picture shows: on the picture as it's shown, and
    on the whole picture it was cut from (the same, when it wasn't cut). (None, None): not
    chosen. Where nobody here chose, the part other servers' people showed, on the picture
    as it was cut round it (and None for the whole one). Nothing is fetched."""
    spot, zoom, across = view_of(settings, mbid)
    if mbid is None:
        return None, None
    if spot is None:
        if _focus(settings, mbid).is_file() or chosen(settings, mbid, "background"):
            return None, None
        taken = _taken_spot(settings, mbid)
        if taken is None or taken[0] != _shown_id(settings, mbid, "background"):
            return None, None
        return taken[1], None
    try:
        whole = images.open_image(_original(settings, mbid).read_bytes())
    except OSError, ImageError:
        return spot, spot
    _, top, _, kept = window(whole.width, whole.height, spot, zoom, across)
    return min(max((spot * whole.height - top) / kept, 0.0), 1.0), spot


def most_zoom(width: int) -> float:
    """How far a picture this wide can be zoomed into."""
    return max(1.0, round(width / MIN_WIDTH, 2))


def _width(body: bytes) -> int:
    return images.open_image(body).width


async def _keep(settings: Settings, mbid: str, kind: Kind, raw: bytes, which: str) -> None:
    whole: bytes | None = None
    try:
        if kind == "logo" and not await asyncio.to_thread(see_through, raw):
            raise NoChoice("That picture's background isn't see-through, so it can't be a logo.")
        if kind == "background":
            # Kept whole, and the one shown cut from it: no taller than a header's may be.
            kept, _ = await asyncio.to_thread(images.thumbnail, raw, WHOLE_BOX)
            whole, body = kept, await asyncio.to_thread(_cut, kept, None)
        else:
            body, _ = await asyncio.to_thread(images.thumbnail, raw, FANART[kind][1])
    except ImageError as exc:
        raise NoChoice("That isn't a picture Humpback can read.") from exc
    if whole is not None:
        # (Another picture: the part chosen of the last one says nothing about this one.)
        await asyncio.to_thread(_focus(settings, mbid).unlink, missing_ok=True)
        await asyncio.to_thread(discover_art.save, _original(settings, mbid), whole)
    await asyncio.to_thread(discover_art.save, path(settings, mbid, kind), body)
    await asyncio.to_thread(discover_art.save, _chosen(settings, mbid, kind), which.encode())


async def _adopt(settings: Settings, mbid: str, artist: Artist) -> bytes:
    """The picture the header has by itself, kept whole as the chosen one, so it can be
    zoomed into: fanart.tv's, else the library's own. NoChoice when there's none here."""
    from humpback.tags.pictures import cover_path

    shown = path(settings, mbid, "background")
    if not shown.is_file():
        found = cover_path(settings.data_dir, (artist.art or "").removeprefix("/own/"), WHOLE_BOX)
        if found is None:
            raise NoChoice("Choose a picture for the header first: then it can be zoomed into.")
        shown = found
    whole = await asyncio.to_thread(shown.read_bytes)
    await asyncio.to_thread(discover_art.save, _original(settings, mbid), whole)
    if not _chosen(settings, mbid, "background").is_file():
        await asyncio.to_thread(
            discover_art.save, _chosen(settings, mbid, "background"), ADOPTED.encode()
        )
    return whole


async def set_spot(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    spot: float | None,
    zoom: float = 1.0,
    across: float = 0.5,
    user_id: int | None = None,
) -> None:
    """Choose which part of the artist's header picture shows (None: as it was by itself),
    how far it's zoomed in and how far across its middle is. The one shown is cut again
    from the whole picture. NoChoice when the artist can't have one, or it can't be zoomed
    that far."""
    mbid = await _mbid(db, http, settings, artist)
    marker = _focus(settings, mbid)
    zoom, across = max(zoom, 1.0), min(max(across, 0.0), 1.0)
    try:
        whole: bytes | None = await asyncio.to_thread(_original(settings, mbid).read_bytes)
    except OSError:
        whole = await _adopt(settings, mbid, artist) if zoom > 1 else None
    if whole is not None and zoom > 1:
        try:
            if zoom > most_zoom(await asyncio.to_thread(_width, whole)) + 0.005:
                raise NoChoice("The picture isn't big enough to zoom in that far.")
        except ImageError as exc:
            raise NoChoice("The picture can't be read.") from exc
    if spot is None and zoom == 1:
        await asyncio.to_thread(marker.unlink, missing_ok=True)
    else:
        spot = None if spot is None else min(max(spot, 0.0), 1.0)
        words = f"{'-' if spot is None else f'{spot:.4f}'} {zoom:.3f} {across:.4f}"
        await asyncio.to_thread(discover_art.save, marker, words.encode())
    if whole is not None:
        try:
            body = await asyncio.to_thread(_cut, whole, spot, zoom, across)
        except ImageError:
            return
        await asyncio.to_thread(discover_art.save, path(settings, mbid, "background"), body)
    await record(db, settings, mbid, "background", user_id)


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
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    query: str | None = None,
) -> tuple[list[Candidate], str | None]:
    """Pictures from the image search for a header: of the artist, or what `query` asks
    for. Only ones known to be at least as wide as a header needs, wide and big ones first.
    And a note when there's nothing."""
    if not settings.searxng_url:
        return [], "Image search isn't set up on this instance (SEARXNG_URL)."
    asked = " ".join((query or "").split())[:200] or f"{artist.title} band"
    try:
        found = await artwork.cached_search(db, http, settings.searxng_url, asked, kind="header")
    except artwork.ArtworkError as exc:
        raise NoChoice(str(exc)) from exc
    big = [c for c in found if (c.width or 0) >= MIN_WIDTH]
    if big:
        return big, None
    return [], (
        "The image search found no picture wide enough for a header."
        if found
        else "The image search found nothing."
    )


# Found logos: the best this many are looked at (each downloaded, up to LOGO_BYTES, within
# LOGO_WAIT seconds), and only those with a see-through background are offered.
LOGO_CHECKED = 24
LOGO_BYTES = 5 * 1024 * 1024
LOGO_WAIT = 8.0
LOGO_AT_ONCE = 6
SEE_THROUGH = "see-through"  # (the search kept under this, once checked)


async def logos_by_search(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    query: str | None = None,
) -> tuple[list[Candidate], str | None]:
    """Logos from the image search: of the artist, or what `query` asks for. Only ones with
    a see-through background (each one looked at), best first. And a note when there's
    nothing."""
    if not settings.searxng_url:
        return [], "Image search isn't set up on this instance (SEARXNG_URL)."
    asked = " ".join((query or "").split())[:200] or f"{artist.title} logo"
    turns = asyncio.Semaphore(LOGO_AT_ONCE)

    async def clear(found: Candidate) -> bool:
        async with turns:
            try:
                raw, _ = await asyncio.wait_for(
                    fetch(http, found.url, max_bytes=LOGO_BYTES), LOGO_WAIT
                )
                return await asyncio.to_thread(see_through, raw)
            except FetchError, ImageError, TimeoutError:
                return False

    async def keep(found: list[Candidate]) -> list[Candidate]:
        looked = found[:LOGO_CHECKED]
        clears = await asyncio.gather(*(clear(c) for c in looked))
        # (Thumbnails from the picture itself: a search engine's lose the see-through part.)
        return [
            dataclasses.replace(c, thumb_url=None)
            for c, ok in zip(looked, clears, strict=True)
            if ok
        ]

    try:
        found = await artwork.cached_checked(
            db, http, settings.searxng_url, asked, "logo", SEE_THROUGH, keep
        )
    except artwork.ArtworkError as exc:
        raise NoChoice(str(exc)) from exc
    if found:
        return found, None
    return [], "The image search found no logo with a see-through background."


async def draft(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    picture_id: str | None,
    token: str | None,
) -> bytes:
    """A picture that could become the header's, whole and as big as it would be kept, to
    look at before choosing it: one of fanart.tv's, or one the search found. Nothing is
    kept. NoChoice when it can't be had."""
    try:
        if token is not None:
            ref = artwork.unsign_ref(settings, token)
            if not ref.startswith(("http://", "https://")):
                raise NoChoice("That isn't a picture from the search.")
            raw, _ = await fetch(http, ref, max_bytes=MAX_BYTES)
        else:
            api_key, _ = await get_fanart_api_key(db, settings)
            mbid = await _mbid(db, http, settings, artist)
            if not api_key:
                raise NoChoice("fanart.tv isn't set up.")
            data = await discover_art.fanart_data(http, settings, api_key, mbid)
            url = next(
                (i["url"] for i in _listed(data, "background") if i["id"] == picture_id), None
            )
            if url is None:
                raise NoChoice("fanart.tv has no such header picture for this artist.")
            raw, _ = await fetch(http, url, max_bytes=MAX_BYTES)
        return (await asyncio.to_thread(images.thumbnail, raw, WHOLE_BOX))[0]
    except (artwork.ArtworkError, SourceError, FetchError, ImageError) as exc:
        raise NoChoice(str(exc) or "The picture couldn't be fetched.") from exc


async def found_logo(http: httpx.AsyncClient, settings: Settings, token: str) -> bytes:
    """A logo the search found, as big as it would be kept, to look at before choosing it.
    Nothing is kept. NoChoice when it can't be had."""
    try:
        ref = artwork.unsign_ref(settings, token)
        if not ref.startswith(("http://", "https://")):
            raise NoChoice("That isn't a picture from the search.")
        raw, _ = await fetch(http, ref, max_bytes=MAX_BYTES)
        return (await asyncio.to_thread(images.thumbnail, raw, FANART["logo"][1]))[0]
    except (artwork.ArtworkError, FetchError, ImageError) as exc:
        raise NoChoice(str(exc) or "The logo couldn't be fetched.") from exc


async def choose_found(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    token: str,
    user_id: int | None = None,
    kind: Kind = "background",
) -> None:
    """Make a picture the image search found the artist's header picture or logo. NoChoice
    when it can't be (a logo that isn't see-through)."""
    mbid = await _mbid(db, http, settings, artist)
    try:
        ref = artwork.unsign_ref(settings, token)
        if not ref.startswith(("http://", "https://")):
            raise NoChoice("That isn't a picture from the search.")
        raw, _ = await fetch(http, ref, max_bytes=MAX_BYTES)
    except (artwork.ArtworkError, FetchError) as exc:
        raise NoChoice(str(exc) or "The picture couldn't be fetched.") from exc
    await _keep(settings, mbid, kind, raw, FOUND)
    await record(db, settings, mbid, kind, user_id, ref=ref)


async def choose(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    picture_id: str,
    user_id: int | None = None,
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
        raise NoChoice(f"The {WHAT[kind]} couldn't be downloaded from fanart.tv.") from exc
    await _keep(settings, mbid, kind, raw, picture_id)
    await record(db, settings, mbid, kind, user_id)


async def upload(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    raw: bytes,
    user_id: int | None = None,
) -> None:
    """Make an uploaded picture the artist's. NoChoice when it won't do (a logo that isn't
    see-through)."""
    mbid = await _mbid(db, http, settings, artist)
    await _keep(settings, mbid, kind, raw, UPLOADED)
    await record(db, settings, mbid, kind, user_id)


# --- a chosen logo, adjusted --------------------------------------------------------------


def _plain(settings: Settings, mbid: str) -> Path:
    """The chosen logo before it was adjusted."""
    return musicbrainz.file_in(folder(settings), mbid, "-logo.plain")


def _adjusted(settings: Settings, mbid: str) -> Path:
    """How the chosen logo was adjusted, and the logo it made (`{"adjust", "made"}`)."""
    return musicbrainz.file_in(folder(settings), mbid, "-logo.adjusted")


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def adjustment(settings: Settings, mbid: str | None) -> LogoAdjust | None:
    """How the logo the artist has now was adjusted (None: it wasn't). Only while it's the
    one that adjusting made: a logo chosen since, or a version used, isn't adjusted."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None
    try:
        said = json.loads(_adjusted(settings, mbid).read_text())
        now = path(settings, mbid, "logo").read_bytes()
        if not isinstance(said, dict) or said.get("made") != _sha(now):
            return None
        return LogoAdjust.model_validate(said.get("adjust"))
    except OSError, ValueError:
        return None


def plain_logo(settings: Settings, mbid: str | None) -> bytes | None:
    """The logo the artist has now, before any adjusting (None: none kept)."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None
    files = [_plain(settings, mbid)] if adjustment(settings, mbid) else []
    for file in [*files, path(settings, mbid, "logo")]:
        try:
            return file.read_bytes()
        except OSError:
            continue
    return None


async def adjust(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    how: LogoAdjust,
    user_id: int | None = None,
) -> None:
    """Adjust the logo chosen for the artist, from how it was before any adjusting (so
    adjusting again doesn't add up). Nothing changed: back to the logo as it was. NoChoice
    when no logo is chosen."""
    mbid = await _mbid(db, http, settings, artist)
    if not chosen(settings, mbid, "logo"):
        raise NoChoice("Choose a logo before adjusting it.")
    plain = await asyncio.to_thread(plain_logo, settings, mbid)
    if plain is None:
        raise NoChoice("Choose a logo before adjusting it.")
    if how.plain():
        body = plain
        await asyncio.to_thread(_adjusted(settings, mbid).unlink, missing_ok=True)
        await asyncio.to_thread(_plain(settings, mbid).unlink, missing_ok=True)
    else:
        try:
            body = await asyncio.to_thread(images.adjust_logo, plain, how)
        except ImageError as exc:
            raise NoChoice("The logo couldn't be read to adjust it.") from exc
        await asyncio.to_thread(discover_art.save, _plain(settings, mbid), plain)
        said = {"adjust": how.model_dump(), "made": _sha(body)}
        await asyncio.to_thread(
            discover_art.save, _adjusted(settings, mbid), json.dumps(said).encode()
        )
    await asyncio.to_thread(discover_art.save, path(settings, mbid, "logo"), body)
    await record(db, settings, mbid, "logo", user_id)


# fanart.tv's logos: 800 x 310, the logo in the middle. A header shows a logo as tall as its
# size allows, so a written one is laid out the same way, to come out as big as theirs.
LOGO_BOX = (800, 310)


def fit_logo(img: Image.Image) -> Image.Image:
    """A written logo the size of fanart.tv's: as big as fits 800 x 310; one wider than
    that shape sits in the middle of it (one narrower stays as wide as it is, so it still
    starts at the left of the header)."""
    box_w, box_h = LOGO_BOX
    scale = min(box_w / img.width, box_h / img.height)
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    img = img.resize(size, Image.Resampling.LANCZOS)
    if img.width < box_w:
        return img
    out = Image.new("RGBA", (box_w, box_h))
    out.alpha_composite(img, (0, (box_h - img.height) // 2))
    return out


async def text_logo(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, spec: TextLogo
) -> bytes:
    """A text logo, as a picture with a see-through background. NoChoice when the font
    isn't offered here or can't be had."""
    from humpback.artwork import text as texts
    from humpback.db.instance import get_fonts

    offered = {name for names in (await get_fonts(db)).values() for name in names}
    if spec.font not in offered:
        raise NoChoice(f"The font {spec.font!r} isn't offered here.")
    try:
        img = await texts.draw(http, settings.data_dir / "fonts", spec)
    except texts.FontError as exc:
        raise NoChoice(str(exc)) from exc
    img = await asyncio.to_thread(fit_logo, img)
    out = io.BytesIO()
    await asyncio.to_thread(img.save, out, "PNG")
    return out.getvalue()


async def choose_text(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    spec: TextLogo,
    user_id: int | None = None,
) -> None:
    """Make a text logo the artist's logo (locked). It stays here: only fanart.tv's are told."""
    mbid = await _mbid(db, http, settings, artist)
    await _keep(settings, mbid, "logo", await text_logo(db, http, settings, spec), TEXT)
    await record(db, settings, mbid, "logo", user_id)


async def _fanart_logo(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, mbid: str, picture_id: str
) -> str | None:
    """The address of one of fanart.tv's logos for the artist (None: it can't be had now)."""
    api_key, _ = await get_fanart_api_key(db, settings)
    if not api_key:
        return None
    try:
        data = await discover_art.fanart_data(http, settings, api_key, mbid)
    except SourceError:
        return None
    return next((i["url"] for i in _listed(data, "logo") if i["id"] == picture_id), None)


async def logo_source(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    picture_id: str | None = None,
    version_id: int | None = None,
) -> tuple[artwork.SourceSpec, LogoAdjust | None]:
    """A header logo as what a round picture can be made from, and how it was adjusted: one
    of fanart.tv's (`picture_id`), one chosen before (`version_id`), or the one the header
    has now. One of fanart.tv's stays known as that; any other is handed over as an upload.
    NoChoice when there's none."""

    def candidate(url: str) -> artwork.SourceSpec:
        return artwork.SourceSpec(kind="candidate", token=artwork.sign_ref(settings, url))

    mbid = await _mbid(db, http, settings, artist)
    if picture_id is not None:
        url = await _fanart_logo(db, http, settings, mbid, picture_id)
        if url is None:
            raise NoChoice("fanart.tv has no such logo for this artist.")
        return candidate(url), None
    adjusted: LogoAdjust | None = None
    if version_id is not None:
        _, found = await _version(db, http, settings, artist, "logo", version_id)
        pid = found.ref if found.source == "fanart" else None
        body = await version_picture(db, http, settings, artist, "logo", version_id, small=False)
    else:
        body = await asyncio.to_thread(plain_logo, settings, mbid)
        if body is None:
            raise NoChoice("The header has no logo yet.")
        adjusted = adjustment(settings, mbid)
        marker = _marker(settings, mbid, "logo")
        pid = marker if marker is not None else _shown_id(settings, mbid, "logo")
    if pid is not None and PICTURE_ID.fullmatch(pid):
        url = await _fanart_logo(db, http, settings, mbid, pid)
        # (A version kept after adjusting isn't fanart.tv's any more: it's handed over as it is.)
        if url is not None and (version_id is None or await _is_theirs(http, url, body)):
            return candidate(url), adjusted
    if body is None:
        raise NoChoice("That one isn't kept any more.")
    try:
        upload_id = await asyncio.to_thread(artwork.save_upload, settings, body)
    except artwork.ArtworkError as exc:
        raise NoChoice(str(exc)) from exc
    return artwork.SourceSpec(kind="upload", upload_id=upload_id), adjusted


async def _is_theirs(http: httpx.AsyncClient, url: str, body: bytes | None) -> bool:
    """Whether a logo kept here is fanart.tv's just as it was (so: not adjusted)."""
    if body is None:
        return True
    try:
        raw, _ = await fetch(http, url, max_bytes=MAX_BYTES)
        plain, _ = await asyncio.to_thread(images.thumbnail, raw, FANART["logo"][1])
    except FetchError, ImageError:
        return False
    return plain == body


async def unchoose(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, kind: Kind
) -> None:
    """Unlocked: back to what's picked by itself, fanart.tv's most liked (looked up again the
    next time it's asked for). What was chosen stays in the versions."""
    mbid = await _mbid(db, http, settings, artist)
    await _first_version(db, settings, mbid, kind)
    gone = [_chosen(settings, mbid, kind), _checked(settings, mbid)]
    if kind == "background":
        gone += [_original(settings, mbid), _focus(settings, mbid)]
    for file in gone:
        await asyncio.to_thread(file.unlink, missing_ok=True)


# --- versions ----------------------------------------------------------------------------------


def _version_file(settings: Settings, sha256: str) -> Path:
    return folder(settings) / "versions" / f"{sha256}.img"


def _marker(settings: Settings, mbid: str, kind: Kind) -> str | None:
    try:
        return _chosen(settings, mbid, kind).read_text().strip() or None
    except OSError:
        return None


def _whole_now(settings: Settings, mbid: str, kind: Kind) -> bytes | None:
    """The artist's picture of this kind as it's kept now, before any cutting."""
    files = [_original(settings, mbid)] if kind == "background" else []
    for file in [*files, path(settings, mbid, kind)]:
        try:
            return file.read_bytes()
        except OSError:
            continue
    return None


def _source(marker: str) -> tuple[str, str | None]:
    """(source, fanart.tv's id) from what the marker says."""
    if PICTURE_ID.fullmatch(marker):
        return "fanart", marker
    return (marker if marker in (FOUND, UPLOADED, ADOPTED, TEXT) else UPLOADED), None


async def record(
    db: AsyncSession,
    settings: Settings,
    mbid: str,
    kind: Kind,
    user_id: int | None,
    *,
    ref: str | None = None,
) -> None:
    """Keep what was just chosen for the artist as a version: the picture as it's kept, and
    (a header picture) which part shows. A picture and then its part, saved together, make
    one version. Nothing when nothing is chosen."""
    marker = _marker(settings, mbid, kind)
    whole = await asyncio.to_thread(_whole_now, settings, mbid, kind)
    if marker is None or whole is None:
        return
    source, fanart_id = _source(marker)
    sha = hashlib.sha256(whole).hexdigest()
    target = _version_file(settings, sha)
    if not target.is_file():
        await asyncio.to_thread(discover_art.save, target, whole)
    view = None
    if kind == "background":
        spot, zoom, across = view_of(settings, mbid)
        if spot is not None or zoom > 1:
            view = {"spot": spot, "zoom": zoom, "across": across}
    now = dt.datetime.now(dt.UTC)
    last = await db.scalar(
        select(ArtistPictureVersion)
        .where(ArtistPictureVersion.mbid == mbid, ArtistPictureVersion.kind == kind)
        .order_by(ArtistPictureVersion.id.desc())
        .limit(1)
    )
    if (
        last is not None
        and last.sha256 == sha
        and last.source == source
        and now - last.updated_at < TOGETHER
    ):
        last.view, last.updated_at = view, now
    else:
        db.add(
            ArtistPictureVersion(
                mbid=mbid,
                kind=kind,
                source=source,
                ref=fanart_id or ref or (last.ref if last and last.sha256 == sha else None),
                sha256=sha,
                view=view,
                chosen_by=user_id,
                created_at=now,
                updated_at=now,
            )
        )
    await db.flush()
    await _let_go(db, settings, mbid, kind, now)
    await db.commit()


async def _first_version(db: AsyncSession, settings: Settings, mbid: str, kind: Kind) -> None:
    """A choice made before versions were kept becomes the artist's first."""
    had = await db.scalar(
        select(ArtistPictureVersion.id)
        .where(ArtistPictureVersion.mbid == mbid, ArtistPictureVersion.kind == kind)
        .limit(1)
    )
    if had is None:
        await record(db, settings, mbid, kind, None)


async def _let_go(
    db: AsyncSession, settings: Settings, mbid: str, kind: str, now: dt.datetime
) -> None:
    """Older versions' whole pictures let go: all but the last ten, and the last 90 days'."""
    rows = (
        await db.scalars(
            select(ArtistPictureVersion)
            .where(
                ArtistPictureVersion.mbid == mbid,
                ArtistPictureVersion.kind == kind,
                ArtistPictureVersion.sha256.is_not(None),
            )
            .order_by(ArtistPictureVersion.id.desc())
            .offset(VERSIONS_KEPT)
        )
    ).all()
    for row in rows:
        if now - row.updated_at < dt.timedelta(days=VERSIONS_DAYS) or row.sha256 is None:
            continue
        gone, row.sha256 = [row.sha256], None
        if row.view and row.view.get(ORIGINAL):  # (a round picture's upload, kept with it)
            gone.append(row.view[ORIGINAL])
            row.view = {k: v for k, v in row.view.items() if k != ORIGINAL}
        await db.flush()
        for sha in gone:
            still = await db.scalar(
                select(ArtistPictureVersion.id)
                .where(
                    or_(
                        ArtistPictureVersion.sha256 == sha,
                        ArtistPictureVersion.view[ORIGINAL].astext == sha,
                    )
                )
                .limit(1)
            )
            if still is None:
                await asyncio.to_thread(_version_file(settings, sha).unlink, missing_ok=True)


async def versions(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, kind: Kind
) -> tuple[list[tuple[ArtistPictureVersion, str | None]], int | None]:
    """The pictures of this kind chosen for the artist here, newest first, with who chose
    each; and which of them it has now (None: none, it's picked by itself)."""
    mbid = await _mbid(db, http, settings, artist)
    await _first_version(db, settings, mbid, kind)
    rows = (
        await db.execute(
            select(ArtistPictureVersion, User.username)
            .outerjoin(User, User.id == ArtistPictureVersion.chosen_by)
            .where(ArtistPictureVersion.mbid == mbid, ArtistPictureVersion.kind == kind)
            .order_by(ArtistPictureVersion.id.desc())
            .limit(VERSIONS_LISTED)
        )
    ).all()
    current: int | None = None
    if _marker(settings, mbid, kind) is not None:
        whole = await asyncio.to_thread(_whole_now, settings, mbid, kind)
        sha = hashlib.sha256(whole).hexdigest() if whole is not None else None
        current = next((v.id for v, _ in rows if v.sha256 == sha), None)
    return [(v, name) for v, name in rows], current


async def _version(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    version_id: int,
) -> tuple[str, ArtistPictureVersion]:
    mbid = await _mbid(db, http, settings, artist)
    found = await db.get(ArtistPictureVersion, version_id)
    if found is None or found.mbid != mbid or found.kind != kind:
        raise NoChoice("No such version of this artist's pictures.")
    return mbid, found


async def version_picture(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    version_id: int,
    *,
    small: bool,
) -> bytes | None:
    """A version's picture, whole or small (None: no longer kept here)."""
    try:
        mbid, found = await _version(db, http, settings, artist, kind, version_id)
    except NoChoice:
        return None
    files = [_version_file(settings, found.sha256)] if found.sha256 else []
    if found.source == "fanart" and found.ref:
        files.append(_preview(settings, mbid, kind, found.ref))
    for file in files:
        try:
            body = await asyncio.to_thread(file.read_bytes)
        except OSError:
            continue
        if not body:
            continue
        if not small:
            return body
        try:
            return (await asyncio.to_thread(images.thumbnail, body, PREVIEW))[0]
        except ImageError:
            return None
    return None


async def use_version(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    kind: Kind,
    version_id: int,
    user_id: int | None = None,
) -> None:
    """Make one of the artist's versions what it has again (locked), with the part of it that
    showed. One of fanart.tv's no longer kept here is fetched again. NoChoice when it can't
    be had."""
    mbid, found = await _version(db, http, settings, artist, kind, version_id)
    whole: bytes | None = None
    if found.sha256:
        try:
            whole = await asyncio.to_thread(_version_file(settings, found.sha256).read_bytes)
        except OSError:
            whole = None
    if whole is None:
        if found.source != "fanart" or not found.ref:
            raise NoChoice("That one isn't kept any more.")
        await choose(db, http, settings, artist, kind, found.ref, user_id)
    else:
        which = found.ref if found.source == "fanart" and found.ref else found.source
        if kind == "background":
            # (Kept as it was: cut again from the whole picture, not made smaller again.)
            await asyncio.to_thread(_focus(settings, mbid).unlink, missing_ok=True)
            await asyncio.to_thread(discover_art.save, _original(settings, mbid), whole)
            try:
                body = await asyncio.to_thread(_cut, whole, None)
            except ImageError as exc:
                raise NoChoice("That picture can't be read.") from exc
        else:
            body = whole
        await asyncio.to_thread(discover_art.save, path(settings, mbid, kind), body)
        await asyncio.to_thread(discover_art.save, _chosen(settings, mbid, kind), which.encode())
    view = found.view or {}
    if kind == "background" and view:
        await set_spot(
            db,
            http,
            settings,
            artist,
            view.get("spot"),
            float(view.get("zoom") or 1.0),
            float(view.get("across", 0.5) or 0.0),
            user_id,
        )
    else:
        await record(db, settings, mbid, kind, user_id, ref=found.ref)


# --- what other servers are told, and told back ---------------------------------------------


def own_choices(settings: Settings) -> dict[str, dict[str, Any]]:
    """The header pictures and logos chosen here from fanart.tv, by the artist's MusicBrainz
    ID: `{"background": {"id", "view"}, "logo": {"id"}}`, either missing. Uploads and pictures
    from the image search stay here: other servers can't fetch them from fanart.tv."""
    out: dict[str, dict[str, Any]] = {}
    for kind in FANART:
        for marker in folder(settings).glob(f"*-{kind}.chosen"):
            mbid = marker.name.removesuffix(f"-{kind}.chosen")
            which = _marker(settings, mbid, kind)
            if not musicbrainz.MBID.fullmatch(mbid) or not which:
                continue
            if not PICTURE_ID.fullmatch(which) or not path(settings, mbid, kind).is_file():
                continue
            one: dict[str, Any] = {"id": which}
            if kind == "background":
                spot, zoom, across = view_of(settings, mbid)
                if spot is not None or zoom > 1:
                    one["view"] = {"spot": spot, "zoom": zoom, "across": across}
            out.setdefault(mbid, {})[kind] = one
    # A part moved on the picture the header had by itself is a choice too: of that picture,
    # as shown (not one cut round the part other servers showed: that's theirs).
    for marker in folder(settings).glob("*-background.focus"):
        mbid = marker.name.removesuffix("-background.focus")
        if not musicbrainz.MBID.fullmatch(mbid) or "background" in out.get(mbid, {}):
            continue
        if _chosen(settings, mbid, "background").is_file():
            continue  # (an upload, a found picture or one kept to zoom into: not fanart.tv's by id)
        which = _shown_id(settings, mbid, "background")
        taken = _taken_spot(settings, mbid)
        if (
            not which
            or not PICTURE_ID.fullmatch(which)
            or (taken and taken[0] == which and taken[2])
        ):
            continue  # (moved on a picture cut round others' part: not on the whole picture)
        spot, zoom, across = view_of(settings, mbid)
        if spot is None:
            continue
        view = {"spot": spot, "zoom": zoom, "across": across}
        out.setdefault(mbid, {})["background"] = {"id": which, "view": view}
    return out


def refresh(settings: Settings, mbids: set[str]) -> None:
    """What's popular changed for these artists: what's picked by itself is picked again the
    next time a page asks (fanart.tv is asked again then)."""
    for mbid in mbids:
        if musicbrainz.MBID.fullmatch(mbid):
            _checked(settings, mbid).unlink(missing_ok=True)
