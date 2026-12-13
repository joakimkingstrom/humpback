"""Listening history from a service's data export, uploaded as a file: Spotify's and Apple
Music's. Read when it's uploaded (no job: it's all there in the file).

- Spotify: the Extended streaming history (Streaming_History_Audio_*.json: `ts`, the end of
  the play, `ms_played`, `master_metadata_*`) or the account data's year of it
  (StreamingHistory_music_*.json, or StreamingHistory*.json: `endTime`, `msPlayed`,
  `artistName`, `trackName`). The zip as it comes, or the files from it.
- Apple Music: "Apple Music Play Activity.csv" from Apple's privacy export (Song Name, Album
  Name, Artist Name or Container Artist Name, Event Start/End Timestamp, Play Duration
  Milliseconds), on its own or in the export's zip (which has a zip inside it).

A play counts once 30 seconds of it were played (as scrobbling counts them, give or take).
Its time is when it started, as scrobblers keep it.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import zipfile
from collections.abc import Iterator
from typing import Any

from humpback.history.lastfm import Scrobble

MIN_MS = 30_000
MAX_MEMBER = 512 * 1024 * 1024  # one file in a zip, unpacked
MAX_TOTAL = 1024 * 1024 * 1024  # all of them
MAX_DEPTH = 2  # a zip in a zip (Apple's) and no further

Play = tuple[Scrobble, int]  # and how long it played (ms)


class FileImportError(Exception):
    pass


def _files(
    name: str, data: bytes, depth: int = 0, budget: list[int] | None = None
) -> Iterator[tuple[str, bytes]]:
    """The files in an upload: itself, or what's in it when it's a zip (and in a zip in it)."""
    budget = budget if budget is not None else [MAX_TOTAL]
    if not zipfile.is_zipfile(io.BytesIO(data)):
        yield name, data
        return
    if depth >= MAX_DEPTH:
        return
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise FileImportError("The zip file couldn't be opened.") from exc
    with archive:
        for info in archive.infolist():
            if info.is_dir() or info.filename.startswith("__MACOSX/"):
                continue
            lower = info.filename.lower()
            if not lower.endswith((".json", ".csv", ".zip")):
                continue
            if info.file_size > MAX_MEMBER or info.file_size > budget[0]:
                raise FileImportError("The zip holds more than can be read at once.")
            budget[0] -= info.file_size
            yield from _files(info.filename, archive.read(info), depth + 1, budget)


def _base(name: str) -> str:
    return name.rsplit("/", 1)[-1].lower()


def _scrobble(when: dt.datetime, artist: Any, album: Any, track: Any) -> Scrobble | None:
    artist = str(artist or "").strip()
    track = str(track or "").strip()
    if not artist or not track:
        return None
    return Scrobble(
        listened_at=when,
        artist=artist,
        album=str(album or "").strip() or None,
        track=track,
        artist_mbid=None,
        release_mbid=None,
        recording_mbid=None,
    )


def _spotify_items(items: list[Any]) -> Iterator[Play]:
    for item in items:
        if not isinstance(item, dict):
            continue
        if "ts" in item:  # the extended history
            ms = item.get("ms_played")
            artist = item.get("master_metadata_album_artist_name")
            track = item.get("master_metadata_track_name")
            album = item.get("master_metadata_album_album_name")
            try:
                end = dt.datetime.fromisoformat(str(item["ts"]).replace("Z", "+00:00"))
            except ValueError:
                continue
        elif "endTime" in item:  # the account data's year
            ms = item.get("msPlayed")
            artist, track, album = item.get("artistName"), item.get("trackName"), None
            try:
                end = dt.datetime.strptime(str(item["endTime"]), "%Y-%m-%d %H:%M")
            except ValueError:
                continue
        else:
            continue
        if not isinstance(ms, int) or ms < MIN_MS:
            continue
        if end.tzinfo is None:
            end = end.replace(tzinfo=dt.UTC)
        scrobble = _scrobble(end - dt.timedelta(milliseconds=ms), artist, album, track)
        if scrobble:
            yield scrobble, ms


def read_spotify(name: str, data: bytes) -> list[Play]:
    plays: list[Play] = []
    seen = False
    for file, body in _files(name, data):
        base = _base(file)
        if not base.endswith(".json") or "video" in base or "podcast" in base:
            continue
        if "streaming" not in base or "history" not in base:
            continue
        try:
            items = json.loads(body)
        except ValueError as exc:
            raise FileImportError(f"{file} isn't the JSON it should be.") from exc
        if isinstance(items, list):
            seen = True
            plays.extend(_spotify_items(items))
    if not seen:
        raise FileImportError(
            "No streaming history found: upload Spotify's zip as it came, or its "
            "Streaming_History_Audio (or StreamingHistory_music) files."
        )
    return plays


def _when(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        when = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=dt.UTC)


def _int(value: str | None) -> int | None:
    try:
        return int(float(value)) if value else None
    except ValueError:
        return None


def read_apple(name: str, data: bytes) -> tuple[list[Play], int]:
    """The plays, and how many were left out for having no artist in the file."""
    plays: list[Play] = []
    no_artist = 0
    seen = False
    for file, body in _files(name, data):
        base = _base(file)
        if not base.endswith(".csv") or "play activity" not in base:
            continue
        seen = True
        text = body.decode("utf-8-sig", errors="replace")
        for row in csv.DictReader(io.StringIO(text)):
            event = (row.get("Event Type") or "PLAY_END").strip()
            media = (row.get("Media Type") or "AUDIO").strip()
            if event not in ("PLAY_END", "") or media not in ("AUDIO", ""):
                continue
            ms = _int(row.get("Play Duration Milliseconds"))
            if ms is None or ms < MIN_MS:
                continue
            start = _when(row.get("Event Start Timestamp"))
            if start is None:
                end = _when(row.get("Event End Timestamp") or row.get("Event Received Timestamp"))
                if end is None:
                    continue
                start = end - dt.timedelta(milliseconds=ms)
            artist = row.get("Artist Name") or row.get("Container Artist Name")
            track = row.get("Song Name") or row.get("Content Name")
            if not track:
                continue
            if not artist:
                no_artist += 1
                continue
            scrobble = _scrobble(start, artist, row.get("Album Name"), track)
            if scrobble:
                plays.append((scrobble, ms))
    if not seen:
        raise FileImportError(
            "No play activity found: upload Apple's export zip as it came, or its "
            '"Apple Music Play Activity.csv".'
        )
    return plays, no_artist
