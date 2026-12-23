"""Lidarr, and the automatic actions for new music."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

LidarrAccess = Literal["admins", "everyone"]


class LidarrAdminOut(BaseModel):
    configured: bool
    url: str | None = None
    root_folder: str | None = None
    quality_profile_id: int | None = None
    metadata_profile_id: int | None = None
    access: LidarrAccess = "admins"


class LidarrCheckIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    api_key: str | None = Field(
        default=None, max_length=100, description="Left out: the saved one."
    )


class LidarrFolderOut(BaseModel):
    path: str
    free_space: int | None = None


class LidarrProfileOut(BaseModel):
    id: int
    name: str


class LidarrOptionsOut(BaseModel):
    """What the Lidarr at that address offers, to choose from."""

    version: str
    root_folders: list[LidarrFolderOut]
    quality_profiles: list[LidarrProfileOut]
    metadata_profiles: list[LidarrProfileOut]


class LidarrIn(LidarrCheckIn):
    root_folder: str = Field(min_length=1, max_length=500)
    quality_profile_id: int
    metadata_profile_id: int
    access: LidarrAccess = "admins"


class LidarrStatusOut(BaseModel):
    available: bool = Field(description="Lidarr is connected and you may use it.")


LidarrAlbumState = Literal["absent", "monitored", "unmonitored", "downloaded"]


class LidarrStatesIn(BaseModel):
    mbids: list[str] = Field(max_length=300, description="Release group MBIDs.")


class LidarrAlbumIn(BaseModel):
    mbid: str = Field(pattern=r"^[0-9a-f-]{36}$", description="The release group's MBID.")
    search: bool = Field(
        default=False,
        description="Have Lidarr search its indexers and download the best now (else it's "
        "only monitored: grabbed when it turns up, or chosen by hand).",
    )


class LidarrAlbumOut(BaseModel):
    id: int
    title: str
    state: LidarrAlbumState


class LidarrReleaseOut(BaseModel):
    guid: str
    indexer_id: int
    indexer: str | None
    title: str
    size: int | None
    quality: str | None
    protocol: str | None = Field(description="torrent or usenet.")
    seeders: int | None
    leechers: int | None
    age_days: int | None
    approved: bool = Field(description="Lidarr would take it (its profile allows it).")
    rejections: list[str]


class LidarrUpgradeReleaseOut(LidarrReleaseOut):
    """A better copy to choose for a quality upgrade."""

    profile_takes: bool = Field(
        description="Lidarr's quality profile ranks it above the files, so Lidarr puts it in "
        "place by itself. When it doesn't, Humpback has Lidarr import it anyway once it's "
        "downloaded, and then stops Lidarr watching the album."
    )


class LidarrUpgradeOut(BaseModel):
    """A copy chosen for a quality upgrade, until a few days after it's in place."""

    title: str
    quality: str | None
    state: Literal["waiting", "importing", "done", "failed"] = Field(
        description="waiting: on its way; importing: Lidarr is putting it in place; done; "
        "failed (the note says why)."
    )
    note: str | None


class LidarrDownloadOut(BaseModel):
    title: str
    quality: str | None
    state: Literal["queued", "downloading", "importing", "failed"]
    progress: float | None = Field(description="How far it is, from 0 to 1.")


class LidarrCopyOut(BaseModel):
    """An album's files as Lidarr has them, for a quality upgrade (humpback.better_copy)."""

    state: Literal["unknown", "absent", "no_files", "elsewhere", "found"] = Field(
        description="unknown: the files have no MusicBrainz tags to find it by; absent: "
        "Lidarr doesn't have the album; no_files: it has the album but no files; elsewhere: "
        "its files are somewhere else; found: its files are these."
    )
    album_id: int | None = Field(description="The album's id in Lidarr.")
    qualities: list[str] = Field(description="The files' qualities, worst first.")
    profile: str | None = Field(description="The quality profile's name.")
    aim: str | None = Field(description="What the profile aims for (its cutoff).")
    wanted: bool = Field(
        description="The files are below the aim: Lidarr would take a better copy by itself."
    )
    downloading: list[LidarrDownloadOut]
    upgrades: list[LidarrUpgradeOut] = Field(
        description="The copies chosen for it lately, the latest first."
    )


class LidarrGrabIn(BaseModel):
    guid: str = Field(min_length=1, max_length=2000)
    indexer_id: int


class LidarrUpgradeGrabIn(LidarrGrabIn):
    """A better copy chosen for a quality upgrade: as found, with its title and quality."""

    title: str = Field(min_length=1, max_length=1000)
    quality: str = Field(min_length=1, max_length=40)


class LidarrArtistOut(BaseModel):
    mbid: str
    name: str
    disambiguation: str | None
    kind: str | None = Field(description="Group, Person, ... as MusicBrainz says.")
    overview: str | None = Field(description="The start of Lidarr's biography.")
    in_lidarr: bool


class LidarrArtistIn(BaseModel):
    mbid: str = Field(pattern=r"^[0-9a-f-]{36}$")
    monitor: Literal["none", "future", "latest", "all"] = Field(
        default="future",
        description="Which albums Lidarr gets: none yet, new ones, the latest and new ones, "
        "or all.",
    )
    search: bool = Field(default=False, description="Look for the monitored albums now.")


class LidarrArtistAddedOut(BaseModel):
    id: int
    name: str


class NewMusicLyricsWrite(BaseModel):
    sidecar: bool = Field(default=True, description="A .lrc (synced) or .txt next to each song.")
    lyricsfile: bool = Field(default=False, description="A .lyricsfile.yaml next to each song.")
    embedded: bool = Field(default=False, description="The plain lyrics in each song's tags.")
    overwrite: bool = Field(default=False, description="Replace lyrics the files already have.")


class NewMusicIn(BaseModel):
    logos: bool = Field(description="fanart.tv's most liked logo for new artists.")
    covers: bool = Field(description="The best cover match for new albums.")
    lyrics: bool = Field(description="Look up lyrics for new albums' songs.")
    lyrics_write: NewMusicLyricsWrite | None = Field(
        default=None,
        description="Where found lyrics are written (tag editing on); none: only looked up.",
    )


class NewMusicOut(NewMusicIn):
    since: dt.datetime | None = Field(description="Added after this counts as new.")
    fanart_ready: bool = Field(description="fanart.tv has an API key (logos need one).")
    folder_ready: bool = Field(description="The music folder is set up (lyrics need it).")
    tag_editing: bool = Field(description="Tag editing is on (writing lyrics needs it).")
