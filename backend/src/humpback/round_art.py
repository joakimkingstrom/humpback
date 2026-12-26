"""An artist's round picture in a library of Humpback's own, as the artwork editor makes it:
one of fanart.tv's logos, a search find, an upload or a text, with a recipe (`Transform`).

A recipe made from one of **fanart.tv's** logos, chosen here by a person, is what other
servers are told about (humpback.federation.friends_pictures, `round`): fanart.tv's id
and the transform, which another server can make again with its own key. Uploads, search
finds and texts stay here. A logo the bulk job put on every artist isn't a person's choice
of that logo, so it isn't told.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging
import random
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
from pydantic import ValidationError
from sqlalchemy import and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import discover_art, musicbrainz
from humpback.artwork import images, sources
from humpback.artwork.fetch import FetchError, fetch
from humpback.artwork.images import Transform
from humpback.config import Settings
from humpback.db.instance import get_fanart_api_key
from humpback.db.models import (
    Artist,
    ArtistArtwork,
    ArtistPictureCount,
    ArtistPictureVersion,
    OwnArtistPicture,
    OwnChosenPicture,
    User,
)
from humpback.tags.pictures import cover_file

if TYPE_CHECKING:
    from humpback.artwork.text import TextLogo

log = logging.getLogger(__name__)

KIND = "round"
BY_JOB = "job"  # (ArtistArtwork.settings["by"]: put on by the bulk job, not chosen one by one)


def recipe(value: Any) -> dict[str, Any] | None:
    """A recipe from elsewhere, read strictly: fanart.tv's id and a transform as the editor
    makes them. None when there's nothing usable in it."""
    from humpback import artist_art

    if not isinstance(value, dict):
        return None
    pid = value.get("id")
    if not isinstance(pid, str) or not artist_art.PICTURE_ID.fullmatch(pid):
        return None
    shape = value.get("transform")
    if not isinstance(shape, dict) or set(shape) - set(Transform.model_fields):
        return None
    try:
        transform = Transform.model_validate(shape, strict=True)
    except ValidationError:
        return None
    return {"id": pid, "transform": transform.model_dump()}


async def own_choices(db: AsyncSession, library_id: int) -> dict[str, dict[str, Any]]:
    """The round pictures people here made from fanart.tv's logos, still the artists'
    pictures, by the artist's MusicBrainz ID: `{"id", "transform"}`."""
    rows = await db.execute(
        select(Artist.mbid, ArtistArtwork.mbid, ArtistArtwork.settings)
        .join(
            ArtistArtwork,
            and_(
                ArtistArtwork.library_id == Artist.library_id,
                ArtistArtwork.item_key == Artist.item_key,
            ),
        )
        .join(
            OwnChosenPicture,
            and_(
                OwnChosenPicture.library_id == Artist.library_id,
                OwnChosenPicture.kind == "artist",
                OwnChosenPicture.item_key == Artist.item_key,
            ),
        )
        .where(Artist.library_id == library_id, ArtistArtwork.source == "fanart")
    )
    out: dict[str, dict[str, Any]] = {}
    for own_mbid, found_mbid, kept in rows:
        mbid = own_mbid or found_mbid
        if not mbid or not musicbrainz.MBID.fullmatch(mbid) or not isinstance(kept, dict):
            continue
        if kept.get("by") == BY_JOB:
            continue
        one = recipe({"id": kept.get("fanart_id"), "transform": kept.get("transform")})
        if one is not None:
            out[mbid] = one
    return out


# --- the lock, and versions ---------------------------------------------------------------------
#
# A round picture made here is **locked**: it comes before the files' own and nothing picked
# by itself replaces it, until it's unlocked. Every one made is kept as a version
# (`artist_picture_versions`, kind `round`, under the artist's MusicBrainz ID or stand-in), with
# its recipe, to be used again.

PICKED = "picked"  # (own_chosen_pictures.kind: one the library's setting picked, not locked)
FILL_AT_MOST = 50  # artists given a picture an hour (fanart.tv is asked for each)


def _mbid(artist: Artist, work: ArtistArtwork | None) -> str:
    from humpback import artist_art

    return artist_art.key_of(artist, artist.mbid or (work.mbid if work is not None else None))


async def locked(db: AsyncSession, artist: Artist) -> bool:
    return (await _chosen_thumb(db, artist, "artist")) is not None


async def locked_keys(db: AsyncSession, library_id: int) -> set[int]:
    return set(
        await db.scalars(
            select(OwnChosenPicture.item_key).where(
                OwnChosenPicture.library_id == library_id, OwnChosenPicture.kind == "artist"
            )
        )
    )


async def _chosen_thumb(db: AsyncSession, artist: Artist, kind: str) -> str | None:
    row = await db.get(OwnChosenPicture, (artist.library_id, kind, artist.item_key))
    return row.thumb if row is not None else None


async def let_go_of_pick(db: AsyncSession, artist: Artist) -> None:
    """One picked by itself goes: something was chosen for the artist."""
    await db.execute(
        delete(OwnChosenPicture).where(
            OwnChosenPicture.library_id == artist.library_id,
            OwnChosenPicture.kind == PICKED,
            OwnChosenPicture.item_key == artist.item_key,
        )
    )


def _version_of(source: str, url: str | None, made: dict[str, Any]) -> tuple[str, str | None]:
    if source == "fanart":
        return source, made.get("fanart_id") or url
    return source[:8], url if source == "search" else None


async def record(
    db: AsyncSession,
    settings: Settings,
    artist: Artist,
    jpeg: bytes,
    source: str,
    url: str | None,
    made: dict[str, Any],
    user_id: int | None,
) -> None:
    """Keep a round picture just made as a version: the picture and its recipe."""
    from humpback import artist_art, discover_art

    work = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
    mbid = _mbid(artist, work)
    sha = hashlib.sha256(jpeg).hexdigest()
    target = artist_art._version_file(settings, sha)
    if not target.is_file():
        await asyncio.to_thread(discover_art.save, target, jpeg)
    source, ref = _version_of(source, url, made)
    now = dt.datetime.now(dt.UTC)
    db.add(
        ArtistPictureVersion(
            mbid=mbid,
            kind=KIND,
            source=source,
            ref=ref,
            sha256=sha,
            view={k: v for k, v in made.items() if k in ("transform", "text", artist_art.ORIGINAL)},
            chosen_by=user_id,
            created_at=now,
            updated_at=now,
        )
    )
    await db.flush()
    await artist_art._let_go(db, settings, mbid, KIND, now)


async def keep_original(settings: Settings, upload: Path) -> str:
    """Keep the upload a round picture was made from, as a version's file is kept. Returns
    its SHA-256, for the recipe."""
    from humpback import artist_art

    data = await asyncio.to_thread(upload.read_bytes)
    sha = hashlib.sha256(data).hexdigest()
    target = artist_art._version_file(settings, sha)
    if not target.is_file():
        await asyncio.to_thread(discover_art.save, target, data)
    return sha


async def _first_version(db: AsyncSession, settings: Settings, artist: Artist) -> None:
    """A round picture made before versions were kept becomes the artist's first."""
    work = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
    thumb = await _chosen_thumb(db, artist, "artist")
    if work is None or thumb is None or not thumb.startswith("/own/"):
        return
    mbid = _mbid(artist, work)
    had = await db.scalar(
        select(ArtistPictureVersion.id)
        .where(ArtistPictureVersion.mbid == mbid, ArtistPictureVersion.kind == KIND)
        .limit(1)
    )
    if had is not None:
        return
    try:
        jpeg = await asyncio.to_thread(
            cover_file(settings.data_dir, thumb.removeprefix("/own/")).read_bytes
        )
    except OSError:
        return
    made = work.settings if isinstance(work.settings, dict) else {}
    await record(
        db, settings, artist, jpeg, work.source or "upload", work.source_url, made, work.updated_by
    )
    work.image_sha256 = hashlib.sha256(jpeg).hexdigest()  # (the same picture, as kept)
    await db.commit()


async def versions(
    db: AsyncSession, settings: Settings, artist: Artist
) -> tuple[list[tuple[ArtistPictureVersion, str | None]], int | None]:
    """The round pictures made for the artist here, newest first, with who made each; and
    which of them it has now (None: none locked)."""
    from humpback import artist_art

    await _first_version(db, settings, artist)
    work = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
    mbid = _mbid(artist, work)
    rows = (
        await db.execute(
            select(ArtistPictureVersion, User.username)
            .outerjoin(User, User.id == ArtistPictureVersion.chosen_by)
            .where(ArtistPictureVersion.mbid == mbid, ArtistPictureVersion.kind == KIND)
            .order_by(ArtistPictureVersion.id.desc())
            .limit(artist_art.VERSIONS_LISTED)
        )
    ).all()
    current = None
    if work is not None and work.image_sha256 and await locked(db, artist):
        current = next((v.id for v, _ in rows if v.sha256 == work.image_sha256), None)
    return [(v, name) for v, name in rows], current


async def _version(db: AsyncSession, artist: Artist, version_id: int) -> ArtistPictureVersion:
    from humpback import artist_art

    work = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
    found = await db.get(ArtistPictureVersion, version_id)
    if found is None or found.mbid != _mbid(artist, work) or found.kind != KIND:
        raise artist_art.NoChoice("No such version of this artist's picture.")
    return found


async def version_picture(
    db: AsyncSession, settings: Settings, artist: Artist, version_id: int, *, small: bool
) -> bytes | None:
    """A version's picture, whole or small (None: no longer kept here)."""
    from humpback import artist_art

    try:
        found = await _version(db, artist, version_id)
    except artist_art.NoChoice:
        return None
    if not found.sha256:
        return None
    try:
        body = await asyncio.to_thread(artist_art._version_file(settings, found.sha256).read_bytes)
    except OSError:
        return None
    if not small:
        return body
    try:
        return (await asyncio.to_thread(images.thumbnail, body, artist_art.PREVIEW))[0]
    except images.ImageError:
        return None


@dataclass
class MadeFrom:
    """What a round picture was made from (one of these), and its recipe."""

    transform: Transform
    fanart_id: str | None = None
    url: str | None = None  # where a search found it
    text: TextLogo | None = None
    original: bytes | None = None  # the upload


async def made_from(
    db: AsyncSession, settings: Settings, artist: Artist, version_id: int | None = None
) -> MadeFrom:
    """What the artist's round picture (or one of its versions) was made from, to use the
    same logo elsewhere. NoChoice, with why, when there's no such logo."""
    from humpback import artist_art
    from humpback.artwork.text import TextLogo

    source: str | None
    if version_id is not None:
        found = await _version(db, artist, version_id)
        source, ref, kept = found.source, found.ref, found.view or {}
    elif await locked(db, artist):
        work = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
        kept = work.settings if work is not None and isinstance(work.settings, dict) else {}
        source = work.source if work is not None else None
        ref = kept.get("fanart_id") if source == "fanart" else work.source_url if work else None
    else:
        picked = await _chosen_thumb(db, artist, PICKED)
        noted = _noted(settings, artist.mbid) if picked and artist.mbid else None
        if noted is None or artist.thumb != picked:
            raise artist_art.NoChoice(
                "The artist logo is the library's own picture. Choose a logo for it first."
            )
        source, ref, kept = "fanart", noted.get("id"), noted
    try:
        transform = Transform.model_validate(kept.get("transform") or {})
        text = TextLogo.model_validate(kept["text"]) if source == "text" else None
    except (KeyError, ValidationError) as exc:
        raise artist_art.NoChoice("How the artist logo was made isn't known.") from exc
    if text is not None:
        return MadeFrom(transform, text=text)
    if source == "fanart" and ref and artist_art.PICTURE_ID.fullmatch(str(ref)):
        return MadeFrom(transform, fanart_id=str(ref))
    if source in ("fanart", "search") and ref and str(ref).startswith(("http://", "https://")):
        return MadeFrom(transform, url=str(ref))
    sha = kept.get(artist_art.ORIGINAL)
    if source == "upload" and isinstance(sha, str):
        try:
            file = artist_art._version_file(settings, sha)
            return MadeFrom(transform, original=await asyncio.to_thread(file.read_bytes))
        except OSError:
            pass
    raise artist_art.NoChoice(
        "Only the finished artist logo is kept, not the logo it was made from. "
        "Choose or upload that logo here instead."
    )


async def use_version(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    version_id: int,
    user_id: int | None,
    *,
    in_worker: bool,
) -> Any:
    """Make one of the artist's round pictures its picture again, locked. One no longer kept
    whole is made again from fanart.tv's logo and its recipe. NoChoice when it can't be had.
    Returns what humpback.artwork.service.keep does."""
    from humpback import artist_art
    from humpback.artwork import service

    found = await _version(db, artist, version_id)
    made = dict(found.view or {})
    jpeg: bytes | None = None
    if found.sha256:
        try:
            jpeg = await asyncio.to_thread(
                artist_art._version_file(settings, found.sha256).read_bytes
            )
        except OSError:
            jpeg = None
    url = found.ref if found.source == "search" else None
    if found.source == "fanart" and found.ref and artist_art.PICTURE_ID.fullmatch(found.ref):
        made["fanart_id"] = found.ref
        if jpeg is None:
            transform = Transform.model_validate(made.get("transform") or {})
            jpeg, url = await make(db, http, settings, artist, found.ref, transform)
    if jpeg is None:
        raise artist_art.NoChoice("That one isn't kept any more.")
    status = "custom" if found.source == "text" else "done"
    return await service.keep(
        db,
        settings,
        artist,
        jpeg,
        source=found.source,
        url=url,
        recipe=made,
        status=status,
        user_id=user_id,
        in_worker=in_worker,
    )


async def make(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    artist: Artist,
    fanart_id: str,
    transform: Transform,
) -> tuple[bytes, str]:
    """A round picture made from one of fanart.tv's logos for the artist, by its id, with a
    recipe: the picture and the logo's address. NoChoice when it can't be."""
    from humpback import artist_art

    api_key, _ = await get_fanart_api_key(db, settings)
    work = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
    mbid = artist.mbid or (work.mbid if work is not None else None)
    if not api_key or not mbid:
        raise artist_art.NoChoice("fanart.tv can't be asked for this artist.")
    try:
        logos = await sources.fanart_logos(http, settings.fanart_api_url, api_key, mbid)
    except sources.SourceError as exc:
        raise artist_art.NoChoice(str(exc)) from exc
    url = next((c.url for c in logos if c.extra.get("id") == fanart_id), None)
    if url is None:
        raise artist_art.NoChoice("fanart.tv doesn't have that logo any more.")
    try:
        data, _ = await fetch(http, url)
        jpeg = await asyncio.to_thread(
            lambda: images.to_jpeg(images.apply_transform(images.open_image(data), transform))
        )
    except (FetchError, images.ImageError) as exc:
        raise artist_art.NoChoice("That logo can't be fetched now.") from exc
    return jpeg, url


async def unlock(db: AsyncSession, artist: Artist) -> None:
    """The picture made here goes back to the library's: one picked by itself, one brought
    over from Plex, or (at the next read of the music folder) the files' own. It stays in
    the versions. The caller commits."""
    await db.execute(
        delete(OwnChosenPicture).where(
            OwnChosenPicture.library_id == artist.library_id,
            OwnChosenPicture.kind == "artist",
            OwnChosenPicture.item_key == artist.item_key,
        )
    )
    brought = await db.get(OwnArtistPicture, (artist.library_id, artist.item_key))
    artist.thumb = await _chosen_thumb(db, artist, PICKED) or (
        brought.thumb if brought is not None else None
    )


# --- picked by itself -------------------------------------------------------------------------
#
# An artist of the library with no picture of its own (none made here, none in the files,
# none brought over from Plex) gets a round picture made by the recipe other servers made
# most (`artist_picture_counts`, kind `round`), as the library's setting says
# (humpback.own_library.picture_pick): the most popular; one of the five most popular
# picked at random, kept until it's picked again (for the artist, or for the whole library);
# or any of the recipes counted, picked again as often as shuffle says (at most hourly: the
# worker's step). What was picked is noted in `artist-art/<mbid>-round.pick`.


def _note(settings: Settings, mbid: str) -> Path:
    from humpback import artist_art

    return musicbrainz.file_in(artist_art.folder(settings), mbid, f"-{KIND}.pick")


def _noted(settings: Settings, mbid: str) -> dict[str, Any] | None:
    try:
        file = _note(settings, mbid)
        said = json.loads(file.read_text())
        at = dt.datetime.fromtimestamp(file.stat().st_mtime, dt.UTC)
    except OSError, ValueError:
        return None
    return said | {"at": at} if isinstance(said, dict) else None


def _wanted(
    counts: list[tuple[str, int, dict[str, Any] | None]],
    pick: str,
    noted: dict[str, Any] | None,
    now: dt.datetime,
    every: dt.timedelta | None = None,
    again: dt.datetime | None = None,
) -> tuple[str, dict[str, Any] | None] | None:
    """Which recipe the artist should have (None: the one it has, as noted)."""
    ranked = sorted(counts, key=lambda c: (-c[1], c[0]))
    if pick == "popular":
        top = ranked[0]
        if noted is None or (noted.get("id"), noted.get("transform")) != (top[0], top[2]):
            return top[0], top[2]
        return None
    kept = (
        noted is not None and noted.get("pick") == pick and (again is None or noted["at"] >= again)
    )
    if pick == "random":
        if kept:
            return None  # (until it's picked again, even when no longer among the five)
        pool = ranked[:POPULAR_PICKS]
    else:
        if kept and noted is not None and every is not None and now - noted["at"] < every:
            return None
        pool = ranked
    one = random.choice(pool)  # noqa: S311 (nothing secret)
    return one[0], one[2]


POPULAR_PICKS = 5


async def fill(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, only: int | None = None
) -> int:
    """Give the library's artists with no picture of their own the popular one, as its
    setting says; let go of what was picked for one that has its own now (`only`: one
    artist, by its key). Returns how many were given one. Commits as it goes (fanart.tv is
    asked for each)."""
    from humpback import own_library, own_pictures
    from humpback.artist_art import NoChoice

    own = await own_library.find(db)
    api_key, _ = await get_fanart_api_key(db, settings)
    if own is None or not api_key:
        return 0
    pick = await own_library.picture_pick(db)
    every = own_library.SHUFFLES[await own_library.shuffle_every(db)]
    again = await own_library.picked_again(db)
    picked = await own_pictures.chosen(db, own.id, own_pictures.PICKED)
    locks = await locked_keys(db, own.id)
    counted = await db.execute(
        select(ArtistPictureCount.mbid, ArtistPictureCount.picture_id,
               ArtistPictureCount.servers, ArtistPictureCount.view)
        .where(ArtistPictureCount.kind == KIND)
    )  # fmt: skip
    counts: dict[str, list[tuple[str, int, dict[str, Any] | None]]] = {}
    for mbid, pid, servers, view in counted:
        counts.setdefault(str(mbid), []).append((str(pid), int(servers), view))
    artists = list(
        await db.scalars(
            select(Artist).where(
                Artist.library_id == own.id,
                Artist.mbid.is_not(None),
                *([Artist.item_key == only] if only is not None else []),
            )
        )
    )
    now = dt.datetime.now(dt.UTC)
    given = 0
    for artist in artists:
        mbid = str(artist.mbid)
        mine = picked.get(artist.item_key)
        own_picture = artist.item_key in locks or (artist.thumb and artist.thumb != mine)
        if own_picture or mbid not in counts or not musicbrainz.MBID.fullmatch(mbid):
            if mine is not None and own_picture:
                await let_go_of_pick(db, artist)
                await db.commit()
            continue
        noted = _noted(settings, mbid) if mine is not None else None
        wanted = _wanted(counts[mbid], pick, noted, now, every, again)
        if wanted is None:
            continue
        if given >= FILL_AT_MOST:
            break
        pid, made = wanted
        try:
            transform = Transform.model_validate(made or {})
            jpeg, _url = await make(db, http, settings, artist, pid, transform)
        except (ValidationError, NoChoice) as exc:
            log.info("A round picture for %s: %s", artist.title, exc)
            continue
        await own_pictures.pick(db, settings.data_dir, artist, jpeg)
        await db.commit()
        note = json.dumps({"id": pid, "transform": transform.model_dump(), "pick": pick})
        await asyncio.to_thread(discover_art.save, _note(settings, mbid), note.encode())
        given += 1
    return given


async def pick_again(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist
) -> None:
    """Pick the artist's round picture again now, when it was picked by itself."""
    if artist.mbid and musicbrainz.MBID.fullmatch(artist.mbid):
        await asyncio.to_thread(_note(settings, artist.mbid).unlink, missing_ok=True)
    await fill(db, http, settings, only=artist.item_key)
