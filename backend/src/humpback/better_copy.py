"""A better copy of an album, through Lidarr: the same album (its release group) in a better
quality than the files have, an MP3 album as FLAC, say. For admins, as Lidarr's other buttons.

Lidarr upgrades files by itself only while they're below what its quality profile aims for
(the cutoff): in a profile that aims for MP3, an MP3 album stays MP3. So the panel shows the
files' quality beside that aim, and offers the better copies the indexers have, to choose
one from; Lidarr downloads it and puts it in place of the old files (a better quality, by the
profile's order, replaces a worse one). While the files are below the aim, Lidarr can also
look by itself.

Only for albums Lidarr has, with these files. The album is found by the files' MusicBrainz
tags: their release group, else the album artist's albums in Lidarr, the one whose releases
include the files' release. Lidarr's paths aren't ours (each has the music where it's
mounted), so its files are these when its paths end with theirs in the music folder (as
humpback.tags.arrivals has it): a copy somewhere else wouldn't change what plays here.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Literal

from humpback.db.models import MediaFile
from humpback.lidarr import LidarrClient
from humpback.musicbrainz import MBID
from humpback.tags.release_match import known_tags

State = Literal["unknown", "absent", "no_files", "elsewhere", "found"]


@dataclass
class Ids:
    """What the files say the album is (the most common of each, among its files)."""

    release: str | None
    group: str | None
    artist: str | None


def ids(files: Iterable[MediaFile]) -> Ids:
    said: dict[str, Counter[str]] = {
        "musicbrainz_albumid": Counter(),
        "musicbrainz_releasegroupid": Counter(),
        "musicbrainz_albumartistid": Counter(),
    }
    for m in files:
        known = known_tags(m)
        for key, counts in said.items():
            for value in known.get(key) or []:
                value = str(value).strip().lower()
                if MBID.fullmatch(value):
                    counts[value] += 1
                    break

    def most(key: str) -> str | None:
        found = said[key].most_common(1)
        return found[0][0] if found else None

    return Ids(
        most("musicbrainz_albumid"),
        most("musicbrainz_releasegroupid"),
        most("musicbrainz_albumartistid"),
    )


async def find(client: LidarrClient, said: Ids) -> dict[str, Any] | None:
    """The album in Lidarr: by its release group, else among the album artist's albums."""
    if said.group and (album := await client.album(said.group)):
        return album
    if said.release and said.artist and (artist := await client.artist(said.artist)):
        for album in await client.artist_albums(int(artist["id"])):
            if any(r.get("foreignReleaseId") == said.release for r in album.get("releases") or []):
                return album
    return None


def ranks(profile: dict[str, Any]) -> dict[int, int]:
    """Each quality's place in the profile, worst first (the qualities in a group share
    theirs). Every quality is in the profile, wanted or not."""
    out: dict[int, int] = {}
    for n, item in enumerate(profile.get("items") or []):
        for member in item.get("items") or [item]:
            quality = (member.get("quality") or {}).get("id")
            if quality is not None:
                out[int(quality)] = n
    return out


def aim(profile: dict[str, Any]) -> str | None:
    """The name of what the profile aims for: a quality, or a group of them."""
    cutoff = profile.get("cutoff")
    for item in profile.get("items") or []:
        quality = item.get("quality") or {}
        if item.get("items") and item.get("id") == cutoff:
            return str(item.get("name") or "") or None
        if not item.get("items") and quality.get("id") == cutoff:
            return str(quality.get("name") or "") or None
    return None


def quality_of(item: dict[str, Any]) -> tuple[int | None, str | None]:
    """A track file's or a release's quality: its id and name."""
    quality = (item.get("quality") or {}).get("quality") or {}
    found = quality.get("id")
    return (int(found) if found is not None else None), quality.get("name")


def same_files(lidarrs: Iterable[str], ours: Iterable[str]) -> bool:
    """Whether Lidarr's files are ours: any of its paths ends with one of ours (a path in
    the music folder)."""
    mine = list(ours)
    return any(
        full == p or full.endswith("/" + p)
        for full in (f.replace("\\", "/") for f in lidarrs if f)
        for p in mine
    )


@dataclass
class Copy:
    """The album as Lidarr has it."""

    state: State
    album: dict[str, Any] | None = None
    profile: dict[str, Any] | None = None
    files: list[dict[str, Any]] = field(default_factory=list)

    @cached_property
    def ranks(self) -> dict[int, int]:
        return ranks(self.profile) if self.profile else {}

    def place(self, item: dict[str, Any]) -> int:
        """A file's or a release's quality's place in the profile (-1: not in it)."""
        q = quality_of(item)[0]
        return self.ranks.get(q, -1) if q is not None else -1

    def worst(self) -> int | None:
        """The place of the worst file's quality in the profile."""
        places = [p for f in self.files if (p := self.place(f)) >= 0]
        return min(places) if places else None

    def qualities(self) -> list[str]:
        """The files' qualities, worst first."""
        found: dict[str, int] = {}
        for f in self.files:
            if name := quality_of(f)[1]:
                found[name] = min(found.get(name, self.place(f)), self.place(f))
        return sorted(found, key=lambda n: found[n])

    def wanted(self) -> bool:
        """Lidarr would take a better copy by itself: the files are below the profile's aim,
        and it allows upgrades."""
        return bool(
            self.profile
            and self.profile.get("upgradeAllowed", True)
            and any(f.get("qualityCutoffNotMet") for f in self.files)
        )

    def better(self, release: dict[str, Any]) -> bool:
        """Whether a release found is better than the worst file."""
        worst = self.worst()
        return worst is not None and self.place(release) > worst


async def look(client: LidarrClient, files: list[MediaFile]) -> Copy:
    """The album's files in Lidarr, with its quality profile."""
    said = ids(files)
    if not (said.group or (said.release and said.artist)):
        return Copy("unknown")
    album = await find(client, said)
    if album is None:
        return Copy("absent")
    album_id = int(album["id"])
    found = await client.track_files(album_id)
    if not found:
        return Copy("no_files", album)
    if not same_files((str(f.get("path") or "") for f in found), (m.path for m in files)):
        return Copy("elsewhere", album)
    artist = album.get("artist") or {}
    profile_id = artist.get("qualityProfileId")
    if profile_id is None and album.get("artistId") is not None:
        profile_id = ((await client.artist_by_id(int(album["artistId"]))) or {}).get(
            "qualityProfileId"
        )
    profile = await client.quality_profile(int(profile_id)) if profile_id is not None else None
    return Copy("found", album, profile, found)


Downloading = Literal["queued", "downloading", "importing", "failed"]


def download_state(item: dict[str, Any]) -> Downloading:
    """Where a download in Lidarr's queue is, in four steps."""
    tracked = str(item.get("trackedDownloadState") or "").lower()
    status = str(item.get("status") or "").lower()
    if tracked in {"importpending", "importing", "imported"}:
        return "importing"
    if status == "failed" or tracked.startswith("failed"):
        return "failed"
    if status in {"queued", "delay", "paused"}:
        return "queued"
    return "downloading"


def progress(item: dict[str, Any]) -> float | None:
    """How far a download is, from 0 to 1."""
    size, left = item.get("size"), item.get("sizeleft")
    if not size or left is None:
        return None
    return max(0.0, min(1.0, 1 - float(left) / float(size)))
