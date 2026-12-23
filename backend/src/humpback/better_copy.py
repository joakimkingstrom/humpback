"""A quality upgrade of an album, through Lidarr: the same album (its release group) in a
better quality than the files have, an MP3 album as FLAC, say. For admins, as Lidarr's other
buttons.

Lidarr upgrades files by itself only while they're below what its quality profile aims for
(the cutoff): in a profile that aims for MP3, an MP3 album stays MP3. So the panel shows the
files' quality beside that aim, and offers the better copies the indexers have, to choose
one from. "Better" goes by the format (`format_rank`: lossless over lossy, then the bitrate),
not by the profile's order, which can rank FLAC below MP3. Copies Lidarr turns down for other
reasons than their quality (another edition, too few seeders) aren't offered.

Lidarr downloads the copy chosen. When its profile ranks it higher than the files, Lidarr
puts it in place by itself; when it doesn't, Lidarr holds the download back ("not an
upgrade"), and the worker (`finish`) has Lidarr import it anyway, in place of the old files.
It then stops Lidarr watching the album, or Lidarr would swap it back for what the profile
prefers. While the files are below the aim, Lidarr can also look by itself.

Only for albums Lidarr has, with these files. The album is found by the files' MusicBrainz
tags: their release group, else the album artist's albums in Lidarr, the one whose releases
include the files' release. Lidarr's paths aren't ours (each has the music where it's
mounted), so its files are these when its paths end with theirs in the music folder (as
humpback.tags.arrivals has it): a copy somewhere else wouldn't change what plays here.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import MediaFile
from humpback.lidarr import LidarrClient, LidarrError
from humpback.musicbrainz import MBID
from humpback.tags.release_match import known_tags

log = logging.getLogger(__name__)

State = Literal["unknown", "absent", "no_files", "elsewhere", "found"]

# How long a chosen copy has to arrive (and be put in place) before it's given up on.
ARRIVE = dt.timedelta(days=7)
# Finished upgrades are shown in the panel this long.
SHOWN = dt.timedelta(days=3)

# Lossless formats, by the start of Lidarr's quality names.
LOSSLESS = ("FLAC", "ALAC", "APE", "WAVPACK", "WAV")
# Lossy ones without a bitrate in their name: about what they come to (kbps).
NAMED_RATES = {"MP3-VBR-V0": 245, "MP3-VBR-V2": 190, "AAC-VBR": 256, "WMA": 128}
VORBIS_RATES = {10: 500, 9: 320, 8: 256, 7: 224, 6: 192, 5: 160}


def format_rank(name: str | None) -> tuple[int, int]:
    """How good a quality is by its format: hi-res lossless, lossless, then lossy by bitrate
    (unknown last). Lidarr's quality names: FLAC 24bit, ALAC, MP3-320, MP3-VBR-V0, AAC-256,
    OGG Vorbis Q9 and so on."""
    upper = (name or "").strip().upper()
    if not upper or upper == "UNKNOWN":
        return (0, 0)
    if upper.startswith(LOSSLESS):
        return (3 if "24" in upper else 2, 0)
    if upper in NAMED_RATES:
        return (1, NAMED_RATES[upper])
    if m := re.search(r"VORBIS Q(\d+)", upper):
        return (1, VORBIS_RATES.get(int(m.group(1)), 128))
    if m := re.search(r"-(\d+)$", upper):
        return (1, int(m.group(1)))
    return (1, 0)


# What Lidarr says when it turns a copy down for its quality alone (by its profile): such a
# copy can still be chosen. Anything else it says (another edition, a year that doesn't
# match, too few seeders) means it isn't this album, or won't download well.
QUALITY_ONLY = (
    "not wanted in profile",
    "meets cutoff",
    "equal or higher preference",
    "not an upgrade",
)


def only_quality(release: dict[str, Any]) -> bool:
    """Whether Lidarr turns the copy down for nothing but its quality (or not at all)."""
    return all(
        any(why in str(r).lower() for why in QUALITY_ONLY) for r in release.get("rejections") or []
    )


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


def cutoff_place(profile: dict[str, Any]) -> int | None:
    """The place in the profile of what it aims for."""
    cutoff = profile.get("cutoff")
    for n, item in enumerate(profile.get("items") or []):
        if item.get("items") and item.get("id") == cutoff:
            return n
        if not item.get("items") and (item.get("quality") or {}).get("id") == cutoff:
            return n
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

    def worst(self) -> tuple[int, int] | None:
        """The worst file's quality, by its format."""
        ranks = [format_rank(quality_of(f)[1]) for f in self.files]
        return min(ranks) if ranks else None

    def qualities(self) -> list[str]:
        """The files' qualities, worst first."""
        names = {n for f in self.files if (n := quality_of(f)[1])}
        return sorted(names, key=format_rank)

    def wanted(self) -> bool:
        """Lidarr would take a better copy by itself: the files are below the profile's aim,
        and it allows upgrades."""
        return bool(
            self.profile
            and self.profile.get("upgradeAllowed", True)
            and any(f.get("qualityCutoffNotMet") for f in self.files)
        )

    def better(self, release: dict[str, Any]) -> bool:
        """Whether a release found is better than the worst file, by its format."""
        worst = self.worst()
        return worst is not None and format_rank(quality_of(release)[1]) > worst

    def profile_takes(self, release: dict[str, Any]) -> bool:
        """Whether Lidarr's profile ranks the release above every file, so Lidarr puts it in
        place by itself (else Humpback has it do so)."""
        places = [self.place(f) for f in self.files]
        return bool(places) and self.place(release) > max(places)

    def below_aim(self, quality: dict[str, Any]) -> bool:
        """Whether a quality is below what the profile aims for (Lidarr would look for
        another copy, if it's watching the album)."""
        aim_place = cutoff_place(self.profile) if self.profile else None
        place = self.place({"quality": {"quality": quality}})
        return aim_place is not None and place < aim_place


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
    return Copy("found", album, await profile_of(client, album), found)


async def profile_of(client: LidarrClient, album: dict[str, Any]) -> dict[str, Any] | None:
    """The quality profile of the album's artist in Lidarr."""
    artist = album.get("artist") or {}
    profile_id = artist.get("qualityProfileId")
    if profile_id is None and album.get("artistId") is not None:
        profile_id = ((await client.artist_by_id(int(album["artistId"]))) or {}).get(
            "qualityProfileId"
        )
    return await client.quality_profile(int(profile_id)) if profile_id is not None else None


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


# --- putting a chosen copy in place (worker) ---------------------------------------------

# How long Lidarr has to put a copy in place once it's been told to.
IMPORTING = dt.timedelta(minutes=15)


def held_back(item: dict[str, Any]) -> bool:
    """Whether Lidarr has downloaded something but won't import it (most often: its profile
    doesn't rank it above the files, "not an upgrade")."""
    state = str(item.get("trackedDownloadState") or "").lower()
    status = str(item.get("trackedDownloadStatus") or "").lower()
    return state == "importblocked" or (state == "importpending" and status == "warning")


def _to_import(item: dict[str, Any], album_id: int, download_id: str) -> dict[str, Any] | None:
    """A file of a download, as Lidarr's manual import takes it (None: Lidarr couldn't match it
    to the album's tracks)."""
    tracks = [int(t["id"]) for t in item.get("tracks") or [] if t.get("id") is not None]
    if (item.get("album") or {}).get("id") != album_id or not tracks or not item.get("path"):
        return None
    return {
        "path": item["path"],
        "artistId": (item.get("artist") or {}).get("id"),
        "albumId": album_id,
        "albumReleaseId": item.get("albumReleaseId"),
        "trackIds": tracks,
        "quality": item.get("quality"),
        "indexerFlags": item.get("indexerFlags") or 0,
        "downloadId": item.get("downloadId") or download_id,
        "disableReleaseSwitching": bool(item.get("disableReleaseSwitching")),
    }


@dataclass
class Step:
    """What happened to an album's chosen copies in one run."""

    state: Literal["waiting", "importing", "done", "failed"]
    note: str | None = None
    quality: str | None = None


async def step(
    client: LidarrClient, album_id: int, quality: str | None, importing: bool, late: bool
) -> Step | None:
    """One look at an album whose chosen copy isn't in place yet (None: nothing new). Lidarr
    is told to import a download it holds back; once the files are as good as the copy, it's
    done (and, when Humpback had it imported, Lidarr stops watching the album if its profile
    would swap the files back)."""
    album = await client.album_by_id(album_id)
    if album is None:
        return Step("failed", "Lidarr doesn't have the album any more.")
    copy = Copy("found", album, await profile_of(client, album), await client.track_files(album_id))
    wanted = format_rank(quality)
    if copy.files and (worst := copy.worst()) is not None and worst >= wanted > (0, 0):
        note = f"{quality} is in place."
        files_quality = (copy.files[0].get("quality") or {}).get("quality") or {}
        if importing and album.get("monitored") and copy.below_aim(files_quality):
            await client.unmonitor(album_id)
            note += " Lidarr no longer watches the album, as its profile would swap it back."
        return Step("done", note)
    if importing:
        if late:
            return Step(
                "failed",
                "Lidarr didn't put it in place. Its queue (Activity → Queue) says why.",
            )
        return None
    queue = [q for q in await client.queue(album_id) if q.get("albumId") in (None, album_id)]
    held = [q for q in queue if held_back(q) and copy.better(q) and q.get("downloadId")]
    if held:
        q = max(held, key=lambda q: format_rank(quality_of(q)[1]))
        download_id = str(q["downloadId"])
        artist_id = album.get("artistId")
        items = await client.manual_import_items(download_id, artist_id)
        files = [f for i in items if (f := _to_import(i, album_id, download_id))]
        if not files:
            return Step(
                "failed",
                "Lidarr couldn't match the download's files to the album's tracks. Import it "
                "in Lidarr (Activity → Queue).",
            )
        await client.manual_import(files)
        return Step("importing", quality=quality_of(q)[1])
    if queue and all(download_state(q) == "failed" for q in queue):
        return Step("failed", "The download failed. Lidarr's queue (Activity → Queue) says why.")
    if late and not queue:
        return Step("failed", "It didn't arrive within a week.")
    return None


async def finish(db: AsyncSession, client: LidarrClient) -> Counter[str]:
    """Every chosen copy that isn't in place yet: one step on (worker)."""
    from sqlalchemy import func

    from humpback.db.models import QualityUpgrade

    waiting = (
        await db.scalars(
            select(QualityUpgrade).where(QualityUpgrade.state.in_(("waiting", "importing")))
        )
    ).all()
    late_ids = set(
        await db.scalars(
            select(QualityUpgrade.id).where(
                QualityUpgrade.state.in_(("waiting", "importing")),
                (
                    (QualityUpgrade.state == "waiting")
                    & (QualityUpgrade.created_at < func.now() - ARRIVE)
                )
                | (
                    (QualityUpgrade.state == "importing")
                    & (QualityUpgrade.updated_at < func.now() - IMPORTING)
                ),
            )
        )
    )
    stats: Counter[str] = Counter()
    for upgrade in waiting:
        try:
            got = await step(
                client,
                upgrade.lidarr_album_id,
                upgrade.quality,
                importing=upgrade.state == "importing",
                late=upgrade.id in late_ids,
            )
        except LidarrError as exc:
            log.info("quality upgrade %s: Lidarr didn't answer (%s)", upgrade.id, exc)
            stats["unanswered"] += 1
            continue
        if got is None:
            continue
        await db.execute(
            update(QualityUpgrade)
            .where(QualityUpgrade.id == upgrade.id)
            .values(
                state=got.state,
                note=got.note,
                quality=got.quality or upgrade.quality,
                updated_at=func.now(),
            )
        )
        stats[got.state] += 1
    await db.commit()
    return stats
