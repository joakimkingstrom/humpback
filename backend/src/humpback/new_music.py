"""Automatic actions for new music: what a server's owner wants done when new artists and
albums arrive in the library of Humpback's own (Settings → New music), done after each scan
of its folders. A Plex library gets none of this: it's only there to be brought over.

- fanart.tv's most liked logo for new artists (the artwork `fanart` job, for those keys);
- the best cover match for new albums (the artwork `covers` job, with the owner's sources);
- lyrics for the new albums' songs (a lyrics lookup, written where the owner chose, when
  tag editing is on for the server).

"New" is having come into the library since the last check (`first_seen_at`: a file's date says
nothing about when it arrived): each run moves that mark on, and turning the first action on
sets it to then, so the library already there isn't worked through. Only what has a file in a
folder with "Actions on import" on counts (`music_folders.new_music`). One notification says
what was found and what's being done (the jobs show on Settings → About → Jobs).
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

from pydantic import BaseModel
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.instance import (
    get_fanart_api_key,
    get_instance_value,
    get_services_off,
    put_instance_value,
)
from humpback.db.models import (
    Album,
    Artist,
    ArtworkJob,
    FileScan,
    Library,
    LibraryConnection,
    MediaFile,
    MusicFolder,
    Track,
    User,
)
from humpback.notifications import NEW_IN_LIBRARY, NEW_MUSIC, Problem, raise_problem

log = logging.getLogger(__name__)

ACTIVE = ("queued", "running")


class LyricsWrite(BaseModel):
    """Where found lyrics go (as on the lyrics page); none of them: only looked up."""

    sidecar: bool = True
    lyricsfile: bool = False
    embedded: bool = False
    overwrite: bool = False


class NewMusicSettings(BaseModel):
    logos: bool = False
    covers: bool = False
    lyrics: bool = False
    lyrics_write: LyricsWrite | None = None
    # Things that came after this are new (moved on after each run).
    since: dt.datetime | None = None


def _key(library_id: int) -> str:
    return f"new-music:{library_id}"


async def load(db: AsyncSession, library_id: int) -> NewMusicSettings:
    return NewMusicSettings.model_validate(await get_instance_value(db, _key(library_id)) or {})


async def save(
    db: AsyncSession, library_id: int, value: NewMusicSettings, now: dt.datetime | None = None
) -> NewMusicSettings:
    """Save the owner's choices; the first one turned on starts the clock (what's in the
    library already isn't new)."""
    old = await load(db, library_id)
    any_on = value.logos or value.covers or value.lyrics
    since = old.since if (old.logos or old.covers or old.lyrics) else None
    value.since = (since or now or dt.datetime.now(dt.UTC)) if any_on else None
    await put_instance_value(db, _key(library_id), value.model_dump(mode="json"))
    return value


async def _new(
    db: AsyncSession, model: Any, conn: LibraryConnection, since: dt.datetime
) -> list[Any]:
    when = model.first_seen_at
    # (Only what has a file in a folder whose "Actions on import" is on.)
    found = select(model).where(
        model.library_id == conn.library_id,
        model.section_key.in_(conn.music_section_keys),
        when > since,
    )
    parent = Track.album_item_key if model is Album else Track.artist_item_key
    found = found.where(
        exists()
        .where(
            Track.library_id == model.library_id,
            parent == model.item_key,
            MediaFile.library_id == Track.library_id,
            MediaFile.item_key == Track.item_key,
            MediaFile.folder_id == MusicFolder.id,
            MusicFolder.new_music,
        )
        .correlate(model)
    )
    return list(await db.scalars(found.order_by(when)))


def _and(items: list[str]) -> str:
    """ "a, b and c"."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _names(items: list[str], most: int = 3) -> str:
    return ", ".join(items[:most]) + (f" and {len(items) - most} more" if len(items) > most else "")


async def act(
    db: AsyncSession, settings: Settings, library_id: int, now: dt.datetime | None = None
) -> dict[str, int]:
    """After a sync: start the chosen jobs for what's new since the last time. Returns how
    many artists and albums were new, and which jobs started (job kind → 1)."""
    from humpback.worker import enqueue_artwork_job, enqueue_lyrics_lookup

    now = now or dt.datetime.now(dt.UTC)
    choices = await load(db, library_id)
    if not (choices.logos or choices.covers or choices.lyrics) or choices.since is None:
        return {}
    conn = await db.scalar(
        select(LibraryConnection)
        .where(LibraryConnection.library_id == library_id, LibraryConnection.is_owner)
        .order_by(LibraryConnection.id)
        .limit(1)
    )
    server = await db.get(Library, library_id)
    if conn is None or server is None or server.kind != "own" or not conn.music_section_keys:
        return {}
    artists = await _new(db, Artist, conn, choices.since)
    albums = await _new(db, Album, conn, choices.since)
    # (Everything that came since is behind us now, whichever folder it's in: artists too, as
    # one can be first seen a scan after its albums, and would otherwise be new every time.)
    seen = [
        await db.scalar(select(func.max(model.first_seen_at)).where(model.library_id == library_id))
        for model in (Album, Artist)
    ]
    newest = max([choices.since, *(at for at in seen if at is not None)])
    if newest > choices.since:
        choices.since = newest
        await put_instance_value(db, _key(library_id), choices.model_dump(mode="json"))
    await db.commit()
    if not artists and not albums:
        return {}

    done: dict[str, int] = {"artists": len(artists), "albums": len(albums)}
    doing: list[str] = []
    notes: list[str] = []
    user = await db.get(User, conn.user_id)
    prefs = (user.preferences or {}) if user else {}
    busy = await db.scalar(
        select(func.count()).where(
            ArtworkJob.library_id == library_id, ArtworkJob.status.in_(ACTIVE)
        )
    )
    jobs: list[ArtworkJob] = []
    if choices.logos and artists:
        api_key, _ = await get_fanart_api_key(db, settings)
        if api_key:
            jobs.append(_artwork(conn, "fanart", {"item_keys": [a.item_key for a in artists]}))
            doing.append("logos")
        else:
            notes.append("No logos: fanart.tv isn't set up (an admin adds its key in Settings).")
    if choices.covers and albums:
        params: dict[str, Any] = {"item_keys": [a.item_key for a in albums]}
        if sources := prefs.get("best_cover_sources"):
            params["sources"] = sources
        jobs.append(_artwork(conn, "covers", params))
        doing.append("covers")
    for job in jobs:
        db.add(job)
    lookup: FileScan | None = None
    if choices.lyrics and albums:
        if not server.local_path_prefix:
            notes.append("No lyrics: the music folder isn't set up (Settings → Library).")
        elif "lrclib" in await get_services_off(db):
            notes.append("No lyrics: LRCLIB is turned off (Settings → Services → Music).")
        else:
            lyrics: dict[str, Any] = {"albums": sorted(a.item_key for a in albums), "mode": "new"}
            write = choices.lyrics_write
            if (
                write
                and server.tag_editing
                and (write.sidecar or write.lyricsfile or write.embedded)
            ):
                lyrics |= {"write": write.model_dump(), "user_id": conn.user_id}
            elif write:
                notes.append("Lyrics only looked up, not written: tag editing is off.")
            lookup = FileScan(library_id=library_id, kind="lyrics", params=lyrics, status="queued")
            db.add(lookup)
            doing.append("lyrics")
    await db.commit()
    for job in jobs:  # one artwork job at a time per server: these wait their turn
        await enqueue_artwork_job(job)
        done[job.kind] = 1
    if lookup is not None:
        await enqueue_lyrics_lookup(lookup)
        done["lyrics"] = 1
    if busy:
        notes.append("They start once the artwork job running now is done.")

    what = " and ".join(p for p in (
        f"{len(albums)} {'album' if len(albums) == 1 else 'albums'}" if albums else "",
        f"{len(artists)} new {'artist' if len(artists) == 1 else 'artists'}" if artists else "",
    ) if p)  # fmt: skip
    # Big to small: "Paramore · After Laughter".
    keys = {a.artist_item_key for a in albums if a.artist_item_key}
    by_key = {
        k: t
        for k, t in await db.execute(
            select(Artist.item_key, Artist.title).where(
                Artist.library_id == library_id, Artist.item_key.in_(keys)
            )
        )
    }
    detail = _names(
        [" · ".join(filter(None, [by_key.get(a.artist_item_key or 0), a.title])) for a in albums]
        or [a.title for a in artists]
    )
    action = (
        "Getting "
        + _and([{"logos": "logos", "covers": "best covers", "lyrics": "lyrics"}[d] for d in doing])
        if doing
        else "Nothing to do for them"
    )
    await raise_problem(
        db,
        Problem(
            key=f"{NEW_MUSIC}{library_id}:{now.isoformat()}",
            user_id=conn.user_id,
            level="info",
            title=f"{NEW_IN_LIBRARY}: {what}",
            detail=" ".join([f"{detail}. {action}.", *notes]),
            link="/settings/about/jobs",
        ),
        now,
    )
    await db.commit()
    return done


def _artwork(conn: LibraryConnection, kind: str, params: dict[str, Any]) -> ArtworkJob:
    return ArtworkJob(
        library_id=conn.library_id,
        connection_id=conn.id,
        kind=kind,
        status="queued",
        params=params,
        progress={},
        stats={},
    )
