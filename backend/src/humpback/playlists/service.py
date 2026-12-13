"""Building a smart playlist into the library, and when to rebuild it."""

from __future__ import annotations

import datetime as dt
import logging
import random
from collections import Counter
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.models import Artist, Library, LibraryConnection, Playlist, Track
from humpback.errors import LibraryError
from humpback.playlists import images
from humpback.playlists.builder import Song, matching_songs, pick
from humpback.playlists.definition import Definition
from humpback.plex.server import AnyClient, client_for, writable
from humpback.security.crypto import DecryptionError

log = logging.getLogger(__name__)

SCHEDULES = {
    "daily": dt.timedelta(days=1),
    "weekly": dt.timedelta(days=7),
    "monthly": dt.timedelta(days=30),
}
# Tracks added to a playlist at a time.
BATCH = 200


class PlaylistError(Exception):
    """Something the user should see, e.g. 'no songs match'."""


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def next_run(schedule: str, after: dt.datetime) -> dt.datetime | None:
    step = SCHEDULES.get(schedule)
    return after + step if step else None


def summarise(songs: list[Song]) -> dict[str, Any]:
    artists = Counter(s.artist or "Unknown" for s in songs)
    return {
        "count": len(songs),
        "duration_ms": sum(s.duration_ms or 0 for s in songs),
        "artists": len(artists),
        "top_artists": [name for name, _ in artists.most_common(5)],
        # A few of its album covers, for a playlist without an image of its own.
        "covers": images.album_thumbs(songs)[:4],
    }


async def select_songs(
    db: AsyncSession, conn: LibraryConnection, definition: Definition, rng: random.Random
) -> tuple[list[Song], int]:
    """The songs a build would use, and how many matched before the limit."""
    songs = await matching_songs(
        db,
        user_id=conn.user_id,
        library_id=conn.library_id,
        sections=list(conn.music_section_keys),
        d=definition,
    )
    return pick(songs, definition, rng), len(songs)


def _client(settings: Settings, http: httpx.AsyncClient, conn: LibraryConnection) -> AnyClient:
    try:
        return client_for(settings, http, conn)
    except DecryptionError as exc:
        raise PlaylistError("Reconnect this server in Settings, then try again.") from exc


async def write_to_library(
    client: AnyClient,
    machine_id: str,
    playlist: Playlist,
    keys: list[int],
) -> int:
    """Create the playlist, or replace an existing one's tracks in place. Returns its key."""
    batches = [keys[i : i + BATCH] for i in range(0, len(keys), BATCH)]
    key = playlist.playlist_key
    if key is not None:
        try:
            await writable(client).clear_playlist(key)
            await writable(client).rename_playlist(key, playlist.name, playlist.description)
        except LibraryError as exc:
            if exc.status != 404:
                raise
            key = None  # deleted since: make a new one
    if key is None:
        key = await writable(client).create_playlist(playlist.name, machine_id, batches[0])
        if playlist.description:
            await writable(client).rename_playlist(key, playlist.name, playlist.description)
        batches = batches[1:]
    for batch in batches:
        await writable(client).add_to_playlist(key, machine_id, batch)
    return key


async def build(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    playlist_id: int,
    rng: random.Random | None = None,
) -> None:
    """Rebuild one playlist, recording the outcome on it."""
    playlist = await db.get(Playlist, playlist_id)
    if playlist is None:
        return
    conn = await db.get(LibraryConnection, playlist.connection_id)
    server = await db.get(Library, conn.library_id) if conn else None
    if conn is None or server is None:
        return
    playlist.status = "running"
    playlist.updated_at = utcnow()
    await db.commit()
    try:
        definition = Definition.model_validate(playlist.definition)
        songs, matched = await select_songs(
            db,
            conn,
            definition,
            rng or random.Random(),  # noqa: S311 - not security
        )
        if not songs:
            raise PlaylistError("No tracks match this playlist; nothing was changed.")
        client = _client(settings, http, conn)
        playlist.playlist_key = await write_to_library(
            client, server.machine_identifier, playlist, [s.item_key for s in songs]
        )
        playlist.status = "ok"
        playlist.error = None
        playlist.last_result = {**summarise(songs), "matched": matched}
        playlist.song_keys = [s.item_key for s in songs]
        try:
            await images.apply(db, http, settings, client, conn, playlist, songs)
        except (*images.IMAGE_ERRORS, LibraryError, httpx.HTTPError) as exc:
            # The tracks are saved either way; the image is tried again next time.
            log.warning("playlist %s: its image: %s", playlist_id, exc)
            playlist.last_result = {**playlist.last_result, "image_error": str(exc)}
    except PlaylistError as exc:
        playlist.status = "error"
        playlist.error = str(exc)
    except (LibraryError, httpx.HTTPError) as exc:
        log.warning("playlist %s: %s", playlist_id, exc)
        playlist.status = "error"
        playlist.error = "The playlist couldn't be saved; try again later."
    now = utcnow()
    playlist.last_built_at = now
    playlist.updated_at = now
    playlist.next_run_at = next_run(playlist.schedule, now)
    await db.commit()


async def remove_from_library(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, playlist: Playlist
) -> None:
    """Delete the library's playlist too (best effort: it may already be gone)."""
    if playlist.playlist_key is None:
        return
    conn = await db.get(LibraryConnection, playlist.connection_id)
    if conn is None:
        return
    try:
        await writable(_client(settings, http, conn)).delete_playlist(playlist.playlist_key)
    except LibraryError as exc:
        if exc.status != 404:
            raise PlaylistError("The playlist couldn't be deleted; try again later.") from exc
    except (PlaylistError, httpx.HTTPError) as exc:
        raise PlaylistError("The playlist couldn't be deleted; try again later.") from exc


# --- M3U ------------------------------------------------------------------------------------


def _library_root(first: str | None, last: str | None) -> str:
    """The folder all of a library's files are in: the common directory of the
    alphabetically first and last paths is common to every path between them."""
    if not first or not last:
        return ""
    # Character by character on purpose: trimmed back to the last separator below, which
    # also works for paths from Windows (backslashes).
    # (os.path.commonprefix does this too, but it's deprecated from Python 3.15.)
    same = next(
        (i for i, (a, b) in enumerate(zip(first, last, strict=False)) if a != b),
        min(len(first), len(last)),
    )
    common = first[:same]
    cut = max(common.rfind("/"), common.rfind("\\"))
    return common[: cut + 1] if cut >= 0 else ""


async def m3u(db: AsyncSession, conn: LibraryConnection, playlist: Playlist, relative: bool) -> str:
    """The last build as an extended M3U: file paths as the library has them, or relative to
    the music library's root folder (for a file saved there)."""
    keys = list(playlist.song_keys)
    rows = (
        await db.execute(
            select(
                Track.item_key,
                Track.title,
                Track.duration_ms,
                Track.file_path,
                func.coalesce(Track.original_title, Artist.title),
            )
            .outerjoin(
                Artist,
                (Artist.library_id == Track.library_id)
                & (Artist.item_key == Track.artist_item_key),
            )
            .where(Track.library_id == conn.library_id, Track.item_key.in_(keys))
        )
    ).all()
    by_key = {r[0]: r for r in rows}
    root = ""
    if relative:
        server = await db.get(Library, conn.library_id)
        if server is not None and server.library_path_prefix:
            root = server.library_path_prefix.rstrip("/") + "/"
        else:
            first, last = (
                await db.execute(
                    select(func.min(Track.file_path), func.max(Track.file_path)).where(
                        Track.library_id == conn.library_id,
                        Track.section_key.in_(conn.music_section_keys),
                    )
                )
            ).one()
            root = _library_root(first, last)
    lines = ["#EXTM3U", f"#PLAYLIST:{_clean(playlist.name)}"]
    for key in keys:
        row = by_key.get(key)
        if row is None:
            continue
        _, title, duration_ms, path, artist = row
        if not path:
            continue
        seconds = round((duration_ms or 0) / 1000) or -1
        lines.append(f"#EXTINF:{seconds},{_clean(artist or '')} - {_clean(title)}")
        lines.append(path[len(root) :] if root and path.startswith(root) else path)
    return "\n".join(lines) + "\n"


def _clean(text: str) -> str:
    """One line of M3U text (no line breaks)."""
    return " ".join(text.split())
