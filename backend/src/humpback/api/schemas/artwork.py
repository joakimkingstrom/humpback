"""Artwork: covers, artist pictures and their sources."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from humpback.api.schemas.settings import BestCoverSource
from humpback.artwork.images import Transform
from humpback.artwork.text import TextLogo

ArtworkStatus = Literal["none", "custom", "done"]


class ArtworkArtistOut(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    status: ArtworkStatus
    source: str | None
    applied_at: dt.datetime | None
    has_mbid: bool
    folder: str | None = Field(default=None, description="Where artist.jpg was last saved.")
    folder_saved_at: dt.datetime | None = Field(
        default=None, description="When it was saved there."
    )
    folder_error: str | None = Field(
        default=None, description="Why artist.jpg wasn't saved, the last time."
    )
    folder_queued: bool = Field(
        default=False, description="Apply: artist.jpg is being written by the worker."
    )
    added_at: dt.datetime | None = Field(default=None, description="Added to the library.")
    locked: bool = Field(
        default=False,
        description="The picture was made here: it stays, before the files' own, until unlocked.",
    )
    picked: bool = Field(
        default=False,
        description="Not locked: picked by itself, from what's popular on other servers.",
    )


class ArtworkArtistPage(BaseModel):
    items: list[ArtworkArtistOut]
    total: int
    counts: dict[str, int] = Field(description="Artists per status, for the filter.")


class ArtworkStatusIn(BaseModel):
    status: ArtworkStatus


class ArtworkBulkStatusIn(BaseModel):
    status: Literal["custom", "done"] = Field(description="New status for every To do artist.")


class ArtworkBulkStatusOut(BaseModel):
    changed: int = Field(description="Artists whose status changed.")


class CandidateOut(BaseModel):
    token: str = Field(description="Signed reference: pass it back to preview or apply.")
    thumb: str = Field(description="Proxied thumbnail URL for <img>.")
    label: str | None
    id: str | None = Field(default=None, description="fanart.tv's: its id for the logo.")
    likes: int | None
    width: int | None
    height: int | None
    up_to: int | None = Field(
        default=None, description="Size not known: at most this many pixels a side."
    )
    servers: int = Field(
        default=0, description="fanart.tv's: how many other servers made a round picture of it."
    )
    transform: Transform | None = Field(
        default=None, description="The recipe most of those servers made it with."
    )


class RoundVersionOut(BaseModel):
    """A round picture made for the artist here, kept."""

    id: int
    source: str = Field(description="fanart, search, upload, text or library.")
    by: str | None = Field(description="Who made it (null: no longer known).")
    at: str = Field(description="When (ISO 8601).")
    transform: Transform | None
    kept: bool = Field(description="It can be used again: kept, or made again from fanart.tv.")


class RoundVersionsOut(BaseModel):
    versions: list[RoundVersionOut] = Field(description="Newest first.")
    current: int | None = Field(description="The one the artist has now (null: none locked).")


class RoundSourceOut(BaseModel):
    """What a round picture was made from (one of these), for the header's logo to be the same."""

    id: str | None = Field(default=None, description="fanart.tv's id for the logo.")
    token: str | None = Field(default=None, description="A search find, as a signed reference.")
    text: TextLogo | None = None
    original: bool = Field(default=False, description="An upload: its file is at `/original`.")
    transform: Transform = Field(description="How the logo was adjusted for the round picture.")


class CandidatesOut(BaseModel):
    candidates: list[CandidateOut]
    note: str | None


class UploadOut(BaseModel):
    upload_id: str


class FontStyles(BaseModel):
    """Which of bold, italic and bold italic a font has of its own."""

    bold: bool
    italic: bool
    bold_italic: bool


class FontGroup(BaseModel):
    name: str
    fonts: list[str]
    # (By font; one missing: not known, as when Google Fonts' catalogue can't be had.)
    styles: dict[str, FontStyles] = {}


FontGroupName = Literal["Sans serif", "Serif", "Display", "Handwriting", "Monospace"]


class FontIn(BaseModel):
    name: str = Field(
        min_length=1, max_length=64, description="A Google Fonts family, any capitals."
    )
    group: FontGroupName | None = Field(
        default=None,
        description="Only needed when the Google Fonts catalogue can't be reached "
        "(otherwise it comes from the catalogue).",
    )


class CatalogueFont(BaseModel):
    name: str
    group: FontGroupName
    offered: bool = Field(description="Already in the list.")


class CataloguePage(BaseModel):
    items: list[CatalogueFont]
    total: int
    available: bool = Field(description="False when Google Fonts couldn't be reached.")


class CoverSourcesSettings(BaseModel):
    """The album cover sources that need nothing set up: on (the default) or off."""

    deezer: bool = True
    itunes: bool = True
    coverartarchive: bool = True
    search: bool = True
    upload: bool = True


class AboutSourcesSettings(BaseModel):
    """Where biographies and reviews come from: the places in the order they come first
    ("nfo": the music folder's own files), and the ones switched off."""

    order: list[str]
    off: list[str] = []
    lastfm_key: bool = Field(
        default=False, description="Whether Last.fm's API key is set (it's asked only then)."
    )


class ServiceOut(BaseModel):
    """An outside service an admin can switch off: whether something's set for it (a key,
    an app, tokens), and whether it's on."""

    id: str
    configured: bool
    enabled: bool


class ServiceEnabledIn(BaseModel):
    enabled: bool


class ServiceUseOut(BaseModel):
    """How much this server asked of an outside service in the last 30 days
    (humpback.service_use)."""

    service: str = Field(
        description="As the services are called here: musicbrainz, fanart, wikipedia, "
        "coverartarchive, lastfm and so on."
    )
    requests: int
    bytes: int = Field(description="What came back.")
    last_at: dt.datetime | None = Field(description="The last request.")


class FanartKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None


class FanartKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[0-9A-Fa-f]{32}$")


class AcoustIdKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None


AlbumCoverState = Literal["missing", "low", "ok", "unchecked"]
AlbumCoverFilter = Literal["needs", "missing", "low", "ok", "all"]
# Under how many pixels (on its shorter side) a cover counts as low resolution.
LOW_RESOLUTIONS = (600, 1000, 1500)
# name: by artist then album; added: newest first; changed: the covers changed here
# most recently first; smallest: no cover first, then the smallest covers (the default,
# except for "all", which is by name).
AlbumCoverSort = Literal["name", "added", "changed", "smallest"]


class AlbumCoverOut(BaseModel):
    item_key: int
    title: str
    artist: str | None
    year: int | None
    thumb: str | None
    width: int | None = Field(description="The cover's size, once measured.")
    height: int | None
    state: AlbumCoverState = Field(
        description="missing: no cover (or one that can't be read); low: under low_px (600 by "
        "default) on its "
        "shorter side; unchecked: not measured yet."
    )
    kept: bool = Field(description="Marked as fine as it is: left out of the lists to improve.")
    source: str | None = Field(
        description="Where the cover came from: a source, library, upload, or friend:<id> (a "
        "paired server's, named in source_name)."
    )
    source_name: str | None = Field(
        default=None, description="The paired server the cover came from, by its name."
    )
    applied_at: dt.datetime | None
    added_at: dt.datetime | None = Field(default=None, description="Added to the library.")


class AlbumCoverPage(BaseModel):
    items: list[AlbumCoverOut]
    total: int
    counts: dict[str, int] = Field(
        description="missing and low (not counting kept ones), ok, unchecked, kept."
    )


class AlbumBestOut(BaseModel):
    outcome: Literal["applied", "not_found", "already"] = Field(
        description="applied: saved; not_found: no cover of this album at least "
        "1000 x 1000 (and square); already: the cover there is at least as big."
    )
    cover: AlbumCoverOut | None = Field(description="The album now (applied, already).")
    source: str | None = Field(description="Where the best match is from.")
    width: int | None
    height: int | None
    problems: list[str] = Field(description="Sources that couldn't be asked, and why.")


class AlbumCoverKeepIn(BaseModel):
    kept: bool


class TidalOut(BaseModel):
    configured: bool
    client_id: str | None


class TidalIn(BaseModel):
    """Both to set, neither to remove."""

    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{8,64}$")
    client_secret: str | None = Field(default=None, min_length=8, max_length=200)


class MusicBrainzContactOut(BaseModel):
    contact: str | None = Field(description="What MusicBrainz is told (none: no contact).")
    source: Literal["settings", "environment"] | None


class MusicBrainzContactIn(BaseModel):
    # An email address or a web page; nothing that could break out of a header.
    contact: str | None = Field(
        default=None,
        max_length=200,
        pattern=r"^(?:[^\s@()]+@[^\s@()]+\.[^\s@()]+|https?://[^\s()]+)$",
    )


class AcoustIdKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{6,64}$")


class PopularityTokenIn(BaseModel):
    """A ListenBrainz account's user token."""

    api_key: str | None = Field(
        default=None, pattern=r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$"
    )


class UnsplashKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{20,100}$")


class ArtworkJobOut(BaseModel):
    id: int
    kind: Literal["fanart", "text", "export", "import", "covers"]
    status: Literal["queued", "running", "succeeded", "failed"]
    progress: dict[str, Any]
    stats: dict[str, Any]
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None
    download: str | None = Field(default=None, description="Export: where to download it.")
    stop_requested: Literal["stop", "cancel"] | None = Field(
        default=None, description="Asked to stop (or cancel): it does so at its next item."
    )


class BestCoversJobIn(BaseModel):
    show: Literal["needs", "missing", "low", "ok"] = Field(
        default="needs",
        description="The albums listed with this filter (and search); ok: upgrade covers "
        "that are fine (a cover is only replaced by a bigger one).",
    )
    item_keys: list[int] | None = Field(
        default=None, max_length=10000, description="These albums instead (the ticked ones)."
    )
    q: str | None = Field(default=None, max_length=200)
    low_px: int = Field(
        default=600, description="Low resolution: under this many pixels (600, 1000 or 1500)."
    )
    sources: list[BestCoverSource] | None = Field(
        default=None,
        min_length=1,
        max_length=5,
        description="Where matches may come from; None: the user's preference.",
    )


class FanartJobIn(BaseModel):
    item_keys: list[int] | None = Field(default=None, max_length=10000)
    status: Literal["none", "custom", "done", "all"] = Field(
        default="none", description="Without item_keys: every artist with this status."
    )
    q: str | None = Field(
        default=None, max_length=200, description="Without item_keys: names containing this."
    )


class TextJobIn(FanartJobIn):
    """Text logos for many artists: each artist's name, in one font and colour, or in one
    picked at random (per artist) from several."""

    fonts: list[str] = Field(min_length=1, max_length=40)
    colours: list[str] = Field(min_length=1, max_length=12)
    case: Literal["none", "upper", "lower"] = "none"

    @field_validator("colours")
    @classmethod
    def _colours(cls, value: list[str]) -> list[str]:
        for colour in value:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
                raise ValueError(f"not a colour: {colour!r}")
        return value


class FolderSettingsIn(BaseModel):
    enabled: bool
    plex_prefix: str | None = Field(default=None, max_length=1000)
    local_prefix: str | None = Field(default=None, max_length=1000)


class FolderExample(BaseModel):
    artist: str
    local_folder: str | None
    exists: bool
    problem: str | None


class FolderSettingsOut(BaseModel):
    enabled: bool
    plex_prefix: str | None
    local_prefix: str | None
    plex_root: str | None = Field(description="The common start of Plex's music paths (a hint).")
    example: FolderExample | None
    checking: bool = Field(default=False, description="The worker is checking the mapping.")
    problem: str | None = Field(default=None, description="From the check: what's wrong.")


class ImportMatchOut(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    status: str | None


class ImportEntryOut(BaseModel):
    index: int
    artist_name: str
    mbid: str | None
    image: str = Field(description="Thumbnail URL of the pack's image.")
    match: ImportMatchOut | None
    matched_by: Literal["mbid", "name"] | None


class ImportPreviewOut(BaseModel):
    import_id: str
    entries: list[ImportEntryOut]
    matched: int
    total: int


class ImportItemIn(BaseModel):
    index: int = Field(ge=0)
    item_key: int


class ImportApplyIn(BaseModel):
    items: list[ImportItemIn] = Field(min_length=1, max_length=20000)


class SkippedItemOut(BaseModel):
    item_key: int
    name: str
    artist: str | None
    thumb: str | None
    skips: int
    plays: int = Field(description="Plays noted as they played.")


class SkipsOut(BaseModel):
    threshold: int = Field(description="Percent heard below which a play counts as skipped.")
    watching: bool = Field(description="Whether any plays have been seen live yet.")
    items: list[SkippedItemOut]


class SkipRateOut(BaseModel):
    threshold: int = Field(description="Percent heard below which a play counts as skipped.")
    watching: bool = Field(description="Whether any plays have been seen live yet.")
    skips: int
    plays: int = Field(description="Plays noted as they played, in the period.")
    min_plays: int = Field(description="Plays an artist needs to be in `artists`.")
    artists: list[SkippedItemOut] = Field(description="Highest share of plays skipped first.")
