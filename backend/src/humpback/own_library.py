"""A library of Humpback's own: the music folder's files, by their tags, as artists, albums
and tracks in the same tables a Plex sync fills (phase 2 of the standalone plan, step 1).

It's one more row in `libraries` (kind "own"), so everything that works on a Plex library
works on it: nothing else has to know where a library's rows came from. The files and their
tags are already read by the music folder's scan (humpback.tags.scan, into `media_files`);
after a scan of this library's folder, `build` turns them into the library.

An item's key is given once, by what it is, never by where its file is (`own_items`), so
renaming or moving files loses nothing that hangs on a key (ratings, plays, playlists):

- an artist: its MusicBrainz id, else its name (as listens are matched);
- an album: its MusicBrainz release id, else its artist, title and year;
- a track: its MusicBrainz track id (the track on that release), else its album, disc,
  number and title.

The tags are taken as they are: nothing is looked up. Covers are the pictures the scan found
(embedded in the files, or cover.jpg and artist.jpg beside them), by their SHA-1
(humpback.library_client). A copy of each is kept for showing large (`keep_covers`), at the
size the admin chose (`cover_px`: 1000 pixels unless they say otherwise, up to "as they
are"); choosing another size makes them again at the next scan.

Everyone on the instance sees all of it: each person has a connection to it (`connect`, as
they'd have to a Plex server) and a row of their own per item (`show`), which is what says
they can see an item everywhere else, and where their ratings and plays of it are kept.
(Playing it, and ratings and plays of its own, are the next steps.)"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from sqlalchemy import delete, func, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, own_merges
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    Album,
    AlbumCover,
    Artist,
    BroughtFact,
    FileScan,
    FolderImage,
    ItemTag,
    Library,
    LibraryConnection,
    LibrarySection,
    MediaFile,
    MusicFolder,
    OwnArtistPicture,
    OwnItem,
    OwnMerge,
    Tag,
    Track,
    User,
    UserItemState,
)
from humpback.library_client import CONNECTION, part_key, thumb
from humpback.music_folders import NotAFolder
from humpback.sync.parse import core_title, normalise_artist, normalise_title
from humpback.sync.popularity import VARIOUS_ARTISTS_MBID
from humpback.sync.runner import upsert_items
from humpback.tags import pictures as kept

KIND = "own"
MACHINE = "own"
SECTION = "1"
NAME = "Your music"
UNKNOWN_ARTIST = "Unknown artist"
UNKNOWN_ALBUM = "Unknown album"
VARIOUS_ARTISTS = "Various Artists"
CHUNK = 1000
# The sizes a cover's kept at, in pixels on its longest side. 0: as large as the picture is.
COVER_SIZES = (600, 1000, 1500, 2000, 3000, 0)
SETTINGS = "own_library"
_MBID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


async def find(db: AsyncSession) -> Library | None:
    found: Library | None = await db.scalar(
        select(Library).where(Library.kind == KIND).order_by(Library.id)
    )
    return found


async def ensure(db: AsyncSession, folder: str, name: str | None = None) -> Library:
    """The library's row, made if there's none, with its first music folder at `folder` (as
    the worker sees it: an absolute path, such as /music). A library that has folders gets
    its first pointed there instead; more are added with music_folders.add."""
    path = music_folders.checked(folder)
    server = await find(db)
    if server is None:
        server = Library(machine_identifier=MACHINE, name=name or NAME, kind=KIND, approved=True)
        db.add(server)
    elif name:
        server.name = name
    # (The files are where they are.)
    # (The server's own row names the first folder too, for what only asks whether there's one.)
    server.library_path_prefix = server.local_path_prefix = path
    await db.flush()
    folders = await music_folders.of(db, server.id)
    if folders:
        if any(f.path == path for f in folders[1:]):
            raise NotAFolder("That folder is one of the library's already.")
        folders[0].path = path
    else:
        db.add(
            MusicFolder(
                library_id=server.id,
                path=path,
                name=music_folders.name_of(path),
                scan_auto=True,
                quick_auto=True,
                tag_editing=server.tag_editing,
            )
        )
    await db.flush()
    return server


async def bare(db: AsyncSession) -> Library:
    """The library's row, made if there's none, with no music folder (yet): for a server
    whose people have a paired server's library shared with them
    (humpback.federation.shared) before it has music of its own."""
    server = await find(db)
    if server is None:
        server = Library(machine_identifier=MACHINE, name=NAME, kind=KIND, approved=True)
        db.add(server)
        await db.flush()
    return server


def _mbid(value: Any) -> str | None:
    """The first MusicBrainz id in a tag (some taggers write several, "a/b" or "a; b")."""
    found = _MBID.search(str(value or ""))
    return found.group(0).lower() if found else None


def _whole(identity: str) -> str | None:
    """The MusicBrainz id an identity is ("mb:<id>"), None for one made of names."""
    return identity[3:] if _MBID.fullmatch(identity[3:]) else None


def _year(tags: dict[str, Any]) -> int | None:
    for name in ("originaldate", "date"):
        found = re.match(r"\d{4}", str(tags.get(name) or ""))
        if found and 1000 <= int(found.group(0)) <= 2999:
            return int(found.group(0))
    return None


def _released(tags: dict[str, Any]) -> dt.date | None:
    for name in ("originaldate", "date"):
        try:
            return dt.date.fromisoformat(str(tags.get(name) or "")[:10])
        except ValueError:
            continue
    return None


@dataclass
class _Album:
    identity: str
    title: str
    artist: str  # the artist's identity
    mbid: str | None
    year: int | None
    released: dt.date | None
    label: str | None
    sort: str | None = None  # what its files say it's sorted by ("Wall, The")
    genres: set[str] = field(default_factory=set)
    tracks: int = 0
    added: float = 0.0
    thumb: str | None = None
    own: bool = False  # described by files of its own (not by a part joined to it)
    others: list[str] = field(default_factory=list)  # a split release's other artists


@dataclass
class _Artist:
    identity: str
    title: str
    mbid: str | None
    sort: str | None = None  # what its files say it's sorted by ("Beatles, The")
    genres: set[str] = field(default_factory=set)
    added: float = 0.0
    thumb: str | None = None
    own: bool = False  # described by files of its own (not by a part joined to it)


def _one(value: Any) -> str | None:
    """A tag's value as one text (the first of several), None when it says nothing."""
    if isinstance(value, list):
        value = value[0] if value else None
    return str(value).strip() or None if value is not None else None


@dataclass
class _Track:
    identity: str
    album: str
    artist: str
    file_id: int
    by: str | None  # who its file says it's by (None: in an artist merged into this one)
    row: dict[str, Any]


@dataclass
class Read:
    """The library the files' tags describe."""

    artists: dict[str, _Artist] = field(default_factory=dict)
    albums: dict[str, _Album] = field(default_factory=dict)
    tracks: dict[str, _Track] = field(default_factory=dict)
    # Files that are a track the library already has from another file (the same track on
    # the same release twice: an MP3 beside a FLAC).
    doubles: int = 0
    # The artists that were joined or merged into another: each one's identity as its files
    # say it, under the identity of the artist it's part of now.
    artist_parts: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class Pictures:
    """The pictures the scan found, by SHA-1: each file's embedded cover (by the file's id),
    and the cover and the artist pictures in the folders (by the folder's path)."""

    embedded: dict[int, str] = field(default_factory=dict)
    covers: dict[str, str] = field(default_factory=dict)
    artists: dict[str, str] = field(default_factory=dict)


@dataclass
class _Said:
    """Who and what a file's tags say it is: the album artist's and the album's identity
    (a MusicBrainz id, else the names), and what joining goes by."""

    album_artist: str
    artist: str
    artist_mbid: str | None
    artist_sort: str | None  # the album artist's sort name, when the tags have one
    title: str
    year: int | None
    album: str
    release: str | None
    group: str | None
    place: tuple[Any, ...]  # where on the album: disc and number, else the title


def _said(tags: dict[str, Any]) -> _Said:
    album_artist = str(tags.get("albumartist") or tags.get("artist") or UNKNOWN_ARTIST)
    artist_mbid = _mbid(tags.get("musicbrainz_albumartistid")) or (
        None if tags.get("albumartist") else _mbid(tags.get("musicbrainz_artistid"))
    )
    artist = f"mb:{artist_mbid}" if artist_mbid else f"name:{normalise_artist(album_artist)}"
    # (The track artist's sort name only when the track artist is the album's.)
    by_track = not tags.get("albumartist") or tags.get("albumartist") == tags.get("artist")
    artist_sort = _one(tags.get("albumartistsort")) or (
        _one(tags.get("artistsort")) if by_track else None
    )
    title = str(tags.get("album") or UNKNOWN_ALBUM)
    year = _year(tags)
    release = _mbid(tags.get("musicbrainz_albumid"))
    disc, number = tags.get("disc"), tags.get("track")
    return _Said(
        album_artist,
        artist,
        artist_mbid,
        artist_sort,
        title,
        year,
        f"mb:{release}" if release else f"{artist}|{normalise_title(title)}|{year or ''}",
        release,
        _mbid(tags.get("musicbrainz_releasegroupid")),
        (disc or 1, number) if number else ("title", normalise_title(str(tags.get("title") or ""))),
    )


# The guests in a track's artist: "Orgone feat. Kelly Finnigan", "Orgone (ft. A Guest)".
# (Little Feat is a band.)
_GUESTS = re.compile(r"(?<!\blittle)\s+[(\[]?(?:feat\.?|ft\.?|featuring)\s+\S.*$", re.I | re.S)

_File = tuple[int, str, int, float, int | None, dict[str, Any]]


def _lead(artist: Any) -> str | None:
    """A track's artist without its guests."""
    name = str(artist or "").strip()
    return _GUESTS.sub("", name).strip() or name or None


def _place(tags: dict[str, Any]) -> tuple[Any, Any]:
    return tags.get("disc") or 1, tags.get("track")


def _one_album(tagged: list[dict[str, Any]]) -> bool:
    """Whether files in one folder with one album title are surely one album, whoever they're
    by: every one numbered, no number with two titles, and no two different years. (Not two
    artists' "Greatest Hits" in a folder of loose files.)"""
    titles: dict[tuple[Any, Any], str] = {}
    for tags in tagged:
        title = normalise_title(str(tags.get("title") or ""))
        if not tags.get("track") or titles.setdefault(_place(tags), title) != title:
            return False
    return len({year for tags in tagged if (year := _year(tags))}) < 2


def _credited(files: list[_File]) -> list[_File]:
    """The files with an album artist each, where their tags name none. Going by the track's
    artist alone, an album with a guest on every track is as many artists, with an album each.

    It's the track's artist without the guests. Where the folder's files are one album (see
    _one_album), it's the same for them all: the one the album's other files name, else who
    most of its tracks are by, else Various Artists."""
    albums: dict[tuple[str, str], list[int]] = {}
    for at, (_, path, _, _, _, tags) in enumerate(files):
        title = normalise_title(str(tags.get("album") or ""))
        albums.setdefault((str(PurePosixPath(path).parent), title), []).append(at)
    out = list(files)
    for (_, title), places in albums.items():
        unnamed = [at for at in places if not files[at][5].get("albumartist")]
        if not unnamed:
            continue
        leads = {at: lead for at in unnamed if (lead := _lead(files[at][5].get("artist")))}
        # (Each track once, also one that's there as an MP3 beside a FLAC.)
        tracks = {(_place(files[at][5]), normalise_artist(lead)) for at, lead in leads.items()}
        by = Counter(name for _, name in tracks)
        named = {
            normalise_artist(str(tags["albumartist"])): tags
            for at in places
            if (tags := files[at][5]).get("albumartist")
        }
        shared: dict[str, Any] | None = None
        if (
            title
            and len(by.keys() | named.keys()) > 1
            and _one_album([files[p][5] for p in places])
        ):
            if len(named) == 1:
                [said] = named.values()
                shared = {
                    "albumartist": said["albumartist"],
                    "musicbrainz_albumartistid": said.get("musicbrainz_albumartistid"),
                }
            elif not named:
                most, count = by.most_common(1)[0]
                if count * 2 > len(tracks):
                    # (Its name and id as a track of theirs has them, one with an id first.)
                    theirs = sorted(
                        (at for at, lead in leads.items() if normalise_artist(lead) == most),
                        key=lambda at: not files[at][5].get("musicbrainz_artistid"),
                    )[0]
                    shared = {
                        "albumartist": leads[theirs],
                        "musicbrainz_albumartistid": files[theirs][5].get("musicbrainz_artistid"),
                    }
                else:
                    shared = {
                        "albumartist": VARIOUS_ARTISTS,
                        "musicbrainz_albumartistid": VARIOUS_ARTISTS_MBID,
                    }
        for at in unnamed:
            tags = files[at][5]
            lead = leads.get(at)
            if shared:
                credit = shared
            elif lead and lead != str(tags.get("artist") or "").strip():
                credit = {
                    "albumartist": lead,
                    "musicbrainz_albumartistid": tags.get("musicbrainz_artistid"),
                }
            else:
                continue
            out[at] = (*files[at][:5], tags | credit)
    return out


@dataclass
class _Part:
    """The files in one folder that say they're the same album."""

    album: str
    release: str | None
    group: str | None
    year: int | None
    places: set[tuple[Any, ...]] = field(default_factory=set)
    clash: bool = False  # two of its own files in one place: not something to join onto

    def goes_with(self, other: _Part) -> bool:
        """Whether the two are halves of one album: nothing in the same place, the same
        release group when both are tagged from MusicBrainz, and no two different years."""
        if self.clash or other.clash or self.places & other.places:
            return False
        if self.release and other.release and (not self.group or self.group != other.group):
            return False
        if self.group and other.group and self.group != other.group:
            return False
        return not (self.year and other.year and self.year != other.year)


# What stands between the artists of a joint credit: "Panopticon / Nechochwen", "A & B".
# (Spaces around a slash: AC/DC is a band.)
_BETWEEN = re.compile(
    r"\s+(?:/|\||&|\+|x|and|with|w/|vs\.?|feat\.?|ft\.?|featuring)\s+|[,;]\s+", re.I
)


@dataclass
class _Names:
    """The names the files give one MusicBrainz artist, compared as listens are matched."""

    alone: Counter[str] = field(default_factory=Counter)  # as an artist: a track's, an album's
    tracks: Counter[str] = field(default_factory=Counter)  # as a track's artist only
    written: dict[str, str] = field(default_factory=dict)  # each as it's first written
    sorts: dict[str, str] = field(default_factory=dict)

    def add(self, name: str, sort: str | None, *, track: bool) -> None:
        key = normalise_artist(name)
        self.alone[key] += 1
        if track:
            self.tracks[key] += 1
        self.written.setdefault(key, name)
        # (Not the two artists' sort name on one of them.)
        if sort and (not _BETWEEN.search(sort) or _BETWEEN.search(name)):
            self.sorts.setdefault(key, sort)

    def own(self, title: str) -> str | None:
        """The artist's own name (its key), when `title` is a joint credit: a side of it that
        the files name this artist by, more often than their tracks are by the two together
        ("Bob Marley & The Wailers" is a name, though a track or two says Bob Marley)."""
        sides = {
            normalise_artist(side)
            for between in _BETWEEN.finditer(title)
            for side in (title[: between.start()], title[between.end() :])
        } - {normalise_artist(title), ""}
        found = max(sides, key=lambda side: (self.alone[side], side), default=None)
        if found is None or self.alone[found] <= self.tracks[normalise_artist(title)]:
            return None
        return found


def _names(files: list[_File], artists: set[str]) -> dict[str, _Names]:
    """What the files call each of these artists, by the artist's identity. (A split
    release has both artists in its album artist, and the first one's id.)"""
    out: dict[str, _Names] = {}
    for *_, tags in files:
        for who, track in (("artist", True), ("albumartist", False)):
            mbid = _mbid(tags.get(f"musicbrainz_{who}id"))
            if f"mb:{mbid}" in artists and (name := _one(tags.get(who))):
                names = out.setdefault(f"mb:{mbid}", _Names())
                names.add(name, _one(tags.get(f"{who}sort")), track=track)
    return out


def _sides(credit: str, by: set[str]) -> list[str]:
    """The artists a joint credit is made of, each one of `by` (both as listens are matched):
    "Panopticon / Nechochwen" is Panopticon and Nechochwen, when both are. Else none."""
    if normalise_artist(credit) in by:
        return [normalise_artist(credit)]
    for between in _BETWEEN.finditer(credit):
        first = normalise_artist(credit[: between.start()])
        if first in by and (rest := _sides(credit[between.end() :], by)):
            return [first, *rest]
    return []


@dataclass
class _Side:
    """One of the artists of a split release."""

    identity: str
    name: str
    sort: str | None


def _splits(files: list[_File], same: Callable[[str], str]) -> dict[str, dict[str, _Side]]:
    """The split releases, by what their files say the album is: each artist on it, by the
    name (as listens are matched), in the order they're credited.

    It's one when the album artist is a joint credit and each of the artists in it has tracks
    of their own there. ("Bootsy Collins & Buckethead" with tracks by one of them, or by the
    two together, is an album they made together: it's listed as it was. So is one by
    "A feat. B", a guest.) `same`: the artist
    an identity is joined or merged into."""
    albums: dict[str, tuple[str, dict[str, _Side]]] = {}
    for *_, tags in files:
        credit = str(tags.get("albumartist") or "")
        name = _lead(tags.get("artist"))
        if not name or not _BETWEEN.search(credit) or _GUESTS.search(credit):
            continue
        key = normalise_artist(name)
        _, by = albums.setdefault(_said(tags).album, (credit, {}))
        mbid = _mbid(tags.get("musicbrainz_artistid"))
        if key not in by or (mbid and not _whole(by[key].identity)):
            sort = _one(tags.get("artistsort"))
            guests = name != str(tags.get("artist")).strip()
            by[key] = _Side(
                same(f"mb:{mbid}" if mbid else f"name:{key}"), name, None if guests else sort
            )
    out: dict[str, dict[str, _Side]] = {}
    for album, (credit, by) in albums.items():
        sides = {name: by[name] for name in _sides(credit, set(by))}
        if len({side.identity for side in sides.values()}) > 1:
            out[album] = sides
    return out


def _name(out: Read, files: list[_File], credits: dict[str, Counter[str]]) -> None:
    """Names the artists that have a MusicBrainz id. Going by the first file alone, one odd
    album could name them all: every compilation was by "Baraka", not Various Artists.

    It's the album artist most of their files have (`credits`; the first of two as common).
    Where that's a joint credit, as a split release's is, it's their own name in it."""
    renamed: set[str] = set()
    for identity, credited in credits.items():
        artist = out.artists[identity]
        title = credited.most_common(1)[0][0]
        if normalise_artist(title) != normalise_artist(artist.title):
            artist.title = title
            renamed.add(identity)
    joint = {i for i in credits if _BETWEEN.search(out.artists[i].title)}
    for identity, names in _names(files, joint | renamed).items():
        artist = out.artists[identity]
        if own := names.own(artist.title):
            artist.title = names.written[own]
            renamed.add(identity)
        if identity in renamed:
            artist.sort = names.sorts.get(normalise_artist(artist.title))


def _alike(name: str) -> str:
    """A name to compare a track's artist with the artist it's under: whichever hyphen."""
    return normalise_artist(name.replace("\u2010", "-").replace("\u2011", "-"))


def _joined(
    files: list[_File], merged_artists: dict[str, str]
) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """What half-tagged files split that is one thing. Two rules:

    An artist with no MusicBrainz id is the artist of the same name that has one, when only
    one artist of that name has: one untagged album doesn't make a second artist.

    Files in one folder with the same album title by the same artist are one album when they
    fit together (see _Part.goes_with), though their release ids differ or some have none:
    an album tagged in two goes from two different releases, or half tagged. (The same
    artist also when an admin merged the two: their halves of an album are one with them.)

    Returns the artist each joined artist identity is, and the album each joined album
    identity is in a folder. Albums and tracks keep the identity the file gave them where
    they can (the first part's, one with a release id before one without), so their keys
    stay."""
    named: dict[str, set[str]] = {}
    for _, _, _, _, _, tags in files:
        said = _said(tags)
        if said.artist_mbid:
            named.setdefault(normalise_artist(said.album_artist), set()).add(said.artist)
    artist_of = {f"name:{name}": next(iter(ids)) for name, ids in named.items() if len(ids) == 1}

    folders: dict[tuple[str, str, str], dict[str, _Part]] = {}
    for _, path, _, _, _, tags in files:
        said = _said(tags)
        folder = str(PurePosixPath(path).parent)
        artist = artist_of.get(said.artist, said.artist)
        artist = merged_artists.get(artist, artist)
        parts = folders.setdefault((folder, artist, normalise_title(said.title)), {})
        part = parts.setdefault(said.album, _Part(said.album, said.release, said.group, said.year))
        part.clash = part.clash or said.place in part.places
        part.places.add(said.place)
    album_of: dict[tuple[str, str], str] = {}
    for (folder, _, _), parts in folders.items():
        if len(parts) < 2:
            continue
        kept: list[_Part] = []
        for part in sorted(parts.values(), key=lambda p: p.release is None):
            onto = next((k for k in kept if k.goes_with(part)), None)
            if onto is None:
                kept.append(part)
                continue
            album_of[(folder, part.album)] = onto.album
            onto.places |= part.places
            onto.group = onto.group or part.group
            onto.year = onto.year or part.year
    return artist_of, album_of


def read(
    files: list[_File],
    root: str,
    pictures: Pictures | None = None,
    *,
    in_order: bool = False,
    merged: dict[str, dict[str, str]] | None = None,
) -> Read:
    """Artists, albums and tracks from the files (id, path under the folder, size, mtime,
    duration, tags), each by its identity. Files in the order of their paths (or as given,
    `in_order`: a library with several folders, the first folder's files first), so which of
    two copies of a track is kept doesn't change from scan to scan.

    An album's cover is the first there is, going through its files: the one in the file,
    else the one in its folder. A track's is its own file's, else its album's. An artist's is
    an artist.jpg beside the file or one folder up (Artist/Album/track, or Artist/track).

    `merged`: the artists and albums an admin said are one (humpback.own_merges), by kind:
    the identity each merged one is now. What's joined or merged is shown as the one it
    became: its name, ids and year come from that one's own files where there are any.

    An artist with a MusicBrainz id can have several names in the files: they go by the one
    most of them have, and by their own name rather than a joint one (see _name).

    A split release (see _splits) is by each of its artists: its first one as any album's, the
    rest as its `others`, and each track is by the one of them who made it."""
    out = Read()
    pictures = pictures or Pictures()
    files = files if in_order else sorted(files, key=lambda f: f[1])
    files = _credited(files)
    merged_artists = (merged or {}).get("artist", {})
    artist_of, album_of = _joined(files, merged_artists)

    def same(identity: str) -> str:
        identity = artist_of.get(identity, identity)
        return merged_artists.get(identity, identity)

    splits = _splits(files, same)
    credits: dict[str, Counter[str]] = {}  # the album artists each MusicBrainz artist is
    parts: set[str] = set()  # the tracks on an album their own tags don't name
    merged_albums = (merged or {}).get("album", {})
    for file_id, path, size, mtime, duration_ms, tags in files:
        said = _said(tags)
        album_artist = said.album_artist
        track_artist = str(tags.get("artist") or album_artist)
        folder = PurePosixPath(path).parent
        title, year = said.title, said.year
        album_id = album_of.get((str(folder), said.album), said.album)
        album_id = merged_albums.get(album_id, album_id)
        artist_id = same(said.artist)
        split = splits.get(said.album, {})
        if split and artist_id not in {side.identity for side in split.values()}:
            artist_id = next(iter(split.values())).identity
        mine = next((side for side in split.values() if side.identity == artist_id), None)
        if mine:
            album_artist = mine.name
        album = out.albums.get(album_id)
        if album is not None and said.album != album_id:
            # A part of another album: by that album's artist, whoever its own tags say.
            artist_id = album.artist
        artist = out.artists.setdefault(
            artist_id, _Artist(artist_id, album_artist, _whole(artist_id), added=mtime)
        )
        if said.artist != artist_id:
            out.artist_parts.setdefault(artist_id, set()).add(said.artist)
        if said.artist == artist_id and not artist.own:
            artist.title, artist.own = album_artist, True
        if said.artist == artist_id and said.artist_mbid:
            credits.setdefault(artist_id, Counter())[album_artist] += 1
        sort = mine.sort if mine else said.artist_sort
        if said.artist == artist_id and sort and not artist.sort:
            artist.sort = sort
        artist.added = min(artist.added, mtime)

        if album is None:
            album = out.albums[album_id] = _Album(
                album_id,
                title,
                artist_id,
                _whole(album_id),
                year,
                _released(tags),
                str(tags["label"]) if tags.get("label") else None,
                added=mtime,
            )
        if said.album == album_id and not album.own:
            # (Its own files say what it's called, not the part that came first.)
            album.own = True
            album.title, album.artist, album.year = title, artist_id, year
            album.released = _released(tags)
            album.label = str(tags["label"]) if tags.get("label") else None
        if said.album == album_id and not album.sort:
            album.sort = _one(tags.get("albumsort"))
        for side in split.values():
            if side.identity != album.artist and side.identity not in album.others:
                album.others.append(side.identity)
        # Who made the track: on a split release, the one of its artists it's by.
        maker = split.get(normalise_artist(_lead(track_artist) or ""))
        maker_id = maker.identity if maker else artist_id
        if maker and maker_id != artist_id:
            artist = out.artists.setdefault(
                maker_id,
                _Artist(maker_id, maker.name, _whole(maker_id), maker.sort, added=mtime),
            )
            artist.added = min(artist.added, mtime)
        album.added = min(album.added, mtime)
        own_cover = pictures.embedded.get(file_id)
        cover = own_cover or pictures.covers.get(str(folder))
        if album.thumb is None and cover:
            album.thumb = thumb(cover)
        if artist.thumb is None:
            portrait = pictures.artists.get(str(folder)) or pictures.artists.get(str(folder.parent))
            if split and normalise_artist(folder.parent.name) != normalise_artist(artist.title):
                portrait = None  # (the picture in a split's folder is of one of them)
            artist.thumb = thumb(portrait) if portrait else None
        genres = _genres_of(tags)
        album.genres |= genres
        artist.genres |= genres

        name = str(tags.get("title") or PurePosixPath(path).stem)
        disc, number = tags.get("disc"), tags.get("track")
        on_release = _mbid(tags.get("musicbrainz_releasetrackid"))
        track_id = (
            f"mb:{on_release}"
            if on_release
            else f"{said.album}|{disc or 1}|{number or 0}|{normalise_title(name)}"
        )
        if track_id in out.tracks:
            out.doubles += 1
            continue
        album.tracks += 1
        if not maker and said.album != album_id:
            parts.add(track_id)
        out.tracks[track_id] = _Track(
            track_id,
            album_id,
            maker_id,
            file_id,
            track_artist if maker or said.artist == artist_id else None,
            {
                "mbid": _mbid(tags.get("musicbrainz_trackid")),
                "title": name,
                "title_sort": _one(tags.get("titlesort")),
                "added_at": dt.datetime.fromtimestamp(mtime, dt.UTC),
                "disc": disc if isinstance(disc, int) else None,
                "number": number if isinstance(number, int) else None,
                "duration_ms": duration_ms,
                "original_title": track_artist
                if normalise_artist(track_artist) != normalise_artist(album_artist)
                else None,
                "title_norm": normalise_title(name),
                "title_core": core_title(name),
                "artist_key": normalise_artist(track_artist),
                "cover_of_tag": _one(tags.get("originalartist")),
                "cover_of_tag_mbid": _mbid(tags.get("musicbrainz_originalartistid")),
                "file_path": str(Path(root) / path),
                "part_key": part_key(str(Path(root) / path), mtime),
                "file_size": size,
                "thumb": thumb(own_cover) if own_cover else None,
            },
        )
    _name(out, files, credits)
    # A part read before its album's own files went by its own artist: by the album's now.
    for track_id in parts:
        out.tracks[track_id].artist = out.albums[out.tracks[track_id].album].artist
    for album in out.albums.values():  # (its own files can come after a part's)
        album.others = [other for other in album.others if other != album.artist]
    # A track says who it's by where that isn't the album's artist.
    for track in out.tracks.values():
        title = out.artists[out.albums[track.album].artist].title
        if _alike(track.by or track.row["artist_key"]) == _alike(title):
            track.row["original_title"] = None
        elif track.by:
            track.row["original_title"] = track.by
    used = {album.artist for album in out.albums.values()}
    used |= {other for album in out.albums.values() for other in album.others}
    used |= {track.artist for track in out.tracks.values()}
    for artist_id in set(out.artists) - used:
        del out.artists[artist_id]
    return out


async def _keys(
    db: AsyncSession, library_id: int, kind: str, identities: list[str]
) -> dict[str, int]:
    """Each identity's key: the one it was given before, or a new one."""
    known = {
        identity: key
        for identity, key in await db.execute(
            select(OwnItem.identity, OwnItem.id).where(
                OwnItem.library_id == library_id, OwnItem.kind == kind
            )
        )
    }
    new = [i for i in identities if i not in known]
    for start in range(0, len(new), CHUNK):
        made = await db.execute(
            insert(OwnItem)
            .values(
                [
                    {"library_id": library_id, "kind": kind, "identity": identity}
                    for identity in new[start : start + CHUNK]
                ]
            )
            .returning(OwnItem.identity, OwnItem.id)
        )
        known.update(dict(made.all()))
    return {identity: known[identity] for identity in identities}


async def _follow(db: AsyncSession, library_id: int, found: Read) -> int:
    """Keys that follow the files: an identity new to the library whose files were another
    item's, one no file stands for any more, becomes that item (its key takes the new
    identity). So a track retitled or given its MusicBrainz ID, or an album or an artist
    renamed, keeps its ratings, plays and playlists. Several new ones from one old one (an
    album split in two): the one with the most of its files. Returns how many followed."""
    stood: dict[int, int | None] = {
        file_id: key
        for file_id, key in await db.execute(
            select(MediaFile.id, MediaFile.item_key).where(
                MediaFile.library_id == library_id, MediaFile.item_key.is_not(None)
            )
        )
    }
    if not stood:
        return 0
    was: dict[int, dict[str, int | None]] = {
        key: {"track": key, "album": album, "artist": artist}
        for key, album, artist in await db.execute(
            select(Track.item_key, Track.album_item_key, Track.artist_item_key).where(
                Track.library_id == library_id, Track.section_key == SECTION
            )
        )
    }
    identity_of: dict[int, str] = {}
    known: dict[str, set[str]] = {"artist": set(), "album": set(), "track": set()}
    for key, kind, identity in await db.execute(
        select(OwnItem.id, OwnItem.kind, OwnItem.identity).where(OwnItem.library_id == library_id)
    ):
        identity_of[key] = identity
        known.setdefault(kind, set()).add(identity)
    # (What's still there: read now, or joined into another and so still looked up by.)
    there = {
        "artist": set(found.artists) | {p for ps in found.artist_parts.values() for p in ps},
        "album": set(found.albums),
        "track": set(found.tracks),
    }
    followed = 0
    for kind in ("artist", "album", "track"):
        votes: dict[str, dict[int, int]] = {}
        for track in found.tracks.values():
            identity = {"artist": track.artist, "album": track.album, "track": track.identity}[kind]
            if identity in known[kind]:
                continue
            old = was.get(stood.get(track.file_id) or -1, {}).get(kind)
            if old is None or identity_of.get(old) in there[kind] or old not in identity_of:
                continue
            counts = votes.setdefault(identity, {})
            counts[old] = counts.get(old, 0) + 1
        taken: set[int] = set()
        for identity, counts in sorted(votes.items(), key=lambda v: -max(v[1].values())):
            chosen = next(
                (k for k, _ in sorted(counts.items(), key=lambda c: -c[1]) if k not in taken),
                None,
            )
            if chosen is None:
                continue
            taken.add(chosen)
            before = identity_of[chosen]
            await db.execute(update(OwnItem).where(OwnItem.id == chosen).values(identity=identity))
            if kind != "track":  # (what was merged into it is merged into it still)
                await db.execute(
                    update(OwnMerge)
                    .where(
                        OwnMerge.library_id == library_id,
                        OwnMerge.kind == kind,
                        OwnMerge.into == before,
                    )
                    .values(into=identity)
                )
            followed += 1
    return followed


def _genres_of(tags: dict[str, Any]) -> set[str]:
    """The genres a file's tags name. Several written as one value with semicolons between
    them ("Indie Pop;Pop Rock", as some taggers write them) are each their own."""
    return {
        one.strip()
        for value in tags.get("genre") or []
        for one in str(value).split(";")
        if one.strip()
    }


async def _genres(db: AsyncSession, library_id: int, tagged: dict[int, set[str]]) -> None:
    """The items' genres, from their files' tags (replacing what they had). Their styles
    and moods stay: those aren't in the tags, they were brought over (humpback.own_import).
    Only what differs is written: a read with nothing new changes none of them."""
    wanted = {key: {g.strip()[:255] for g in genres if g.strip()} for key, genres in tagged.items()}
    keys = list(wanted)
    had: dict[int, dict[str, int]] = {}
    for start in range(0, len(keys), CHUNK):
        for key, tag_id, name in await db.execute(
            select(ItemTag.item_key, Tag.id, Tag.name)
            .join(Tag, ItemTag.tag_id == Tag.id)
            .where(
                ItemTag.library_id == library_id,
                ItemTag.item_key.in_(keys[start : start + CHUNK]),
                Tag.library_id == library_id,
                Tag.kind == "genre",
            )
        ):
            had.setdefault(key, {})[name] = tag_id
    gone = [
        (key, tag_id)
        for key in keys
        for name, tag_id in had.get(key, {}).items()
        if name not in wanted[key]
    ]
    for start in range(0, len(gone), CHUNK):
        await db.execute(
            delete(ItemTag).where(
                ItemTag.library_id == library_id,
                tuple_(ItemTag.item_key, ItemTag.tag_id).in_(gone[start : start + CHUNK]),
            )
        )
    new = [(key, name) for key in keys for name in sorted(wanted[key] - had.get(key, {}).keys())]
    names = sorted({name for _, name in new})
    ids: dict[str, int] = {}
    for start in range(0, len(names), CHUNK):
        values = insert(Tag).values(
            [
                {"library_id": library_id, "kind": "genre", "name": name}
                for name in names[start : start + CHUNK]
            ]
        )
        upsert = values.on_conflict_do_update(
            index_elements=["library_id", "kind", "name"], set_={"name": values.excluded.name}
        ).returning(Tag.name, Tag.id)
        ids.update(dict((await db.execute(upsert)).all()))
    rows = [{"library_id": library_id, "item_key": key, "tag_id": ids[name]} for key, name in new]
    for start in range(0, len(rows), CHUNK):
        await db.execute(
            insert(ItemTag).values(rows[start : start + CHUNK]).on_conflict_do_nothing()
        )


async def _store(
    db: AsyncSession,
    model: type[Artist] | type[Album] | type[Track],
    sid: int,
    rows: list[dict[str, Any]],
    started: dt.datetime,
) -> list[int]:
    """Write the rows that aren't in the library already as they are here (a scan that found
    nothing new writes nothing: a hundred thousand tracks are compared, not stored again).
    Returns the keys of the folder's items that are no longer among them."""
    columns = [c for c in (rows[0] if rows else {}) if c not in ("library_id", "last_seen_at")]
    kept: dict[int, tuple[Any, ...]] = {}
    if columns:
        for row in await db.execute(
            select(model.item_key, *(getattr(model, c) for c in columns)).where(
                model.library_id == sid, model.section_key == SECTION
            )
        ):
            kept[row[0]] = tuple(row[1:])
    else:
        kept = dict.fromkeys(
            await db.scalars(
                select(model.item_key).where(model.library_id == sid, model.section_key == SECTION)
            ),
            (),
        )
    changed = [
        row | {"last_seen_at": started}
        for row in rows
        if kept.get(row["item_key"]) != tuple(row[c] for c in columns)
    ]
    for start in range(0, len(changed), CHUNK):
        await upsert_items(db, model, changed[start : start + CHUNK])
    return sorted(kept.keys() - {row["item_key"] for row in rows})


async def build(db: AsyncSession, server: Library) -> dict[str, int]:
    """The library from the files the scan has read: new items added, changed ones updated,
    and those whose files are gone taken out (with what hung on them). Only what differs is
    written. Returns the counts."""
    assert server.kind == KIND
    started = dt.datetime.now(dt.UTC)
    # Every file by its whole path, the folders in their order: the same track in two
    # folders is the first folder's file.
    folders = await music_folders.of(db, server.id)
    place = {f.id: (n, f.path) for n, f in enumerate(folders)}

    def whole(folder_id: int | None, path: str) -> str:
        return str(PurePosixPath(place[folder_id][1]) / path) if folder_id in place else path

    files = sorted(
        (
            (file_id, whole(folder_id, path), size, mtime, duration_ms, tags or {}, folder_id)
            for file_id, folder_id, path, size, mtime, duration_ms, tags in await db.execute(
                select(
                    MediaFile.id,
                    MediaFile.folder_id,
                    MediaFile.path,
                    MediaFile.size,
                    MediaFile.mtime,
                    MediaFile.duration_ms,
                    MediaFile.tags,
                ).where(MediaFile.library_id == server.id, MediaFile.error.is_(None))
            )
            if folder_id in place
        ),
        key=lambda f: (place[f[6]][0], f[1]),
    )
    sid = server.id
    pictures = Pictures(
        embedded={
            file_id: str(cover["sha1"])
            for file_id, cover in await db.execute(
                select(MediaFile.id, MediaFile.cover).where(
                    MediaFile.library_id == sid, MediaFile.cover.is_not(None)
                )
            )
            if cover.get("sha1")
        }
    )
    for folder_id, path, kind, sha1 in await db.execute(
        select(FolderImage.folder_id, FolderImage.path, FolderImage.kind, FolderImage.sha1)
        .where(
            FolderImage.library_id == sid,
            FolderImage.sha1.is_not(None),
            FolderImage.error.is_(None),
        )
        .order_by(FolderImage.path)
    ):
        into = pictures.artists if kind == "artist" else pictures.covers
        into.setdefault(str(PurePosixPath(whole(folder_id, path)).parent), str(sha1))
    found = read(
        [f[:6] for f in files],
        "/",
        pictures,
        in_order=True,
        merged=await own_merges.of(db, sid),
    )
    await _follow(db, sid, found)
    artist_keys = await _keys(db, sid, "artist", list(found.artists))
    album_keys = await _keys(db, sid, "album", list(found.albums))
    track_keys = await _keys(db, sid, "track", list(found.tracks))

    def common(key: int, title: str, mbid: str | None, added: float) -> dict[str, Any]:
        return {
            "library_id": sid,
            "item_key": key,
            "section_key": SECTION,
            "mbid": mbid,
            "title": title,
            "added_at": dt.datetime.fromtimestamp(added, dt.UTC),
            "last_seen_at": started,
        }

    # Pictures brought over from Plex (humpback.own_import): an artist.jpg in the folder comes
    # first unless Plex's were chosen to, and the large picture behind an artist's page is
    # only ever a brought one.
    plex_first = await plex_pictures_first(db)
    brought = {
        key: (portrait, art)
        for key, portrait, art in await db.execute(
            select(OwnArtistPicture.item_key, OwnArtistPicture.thumb, OwnArtistPicture.art).where(
                OwnArtistPicture.library_id == sid
            )
        )
    }
    # (A picture chosen here comes before them all: humpback.own_pictures.)
    from humpback import own_pictures

    chosen_artists = await own_pictures.chosen(db, sid, "artist")
    chosen_albums = await own_pictures.chosen(db, sid, "album")
    # (One the library's setting picked comes last: humpback.round_art.)
    picked_artists = await own_pictures.chosen(db, sid, own_pictures.PICKED)
    # An artist with no picture of its own has the picture of an artist that was joined or
    # merged into it: one chosen for it, or brought over for it, under the key it had.
    parts = {identity for identities in found.artist_parts.values() for identity in identities}
    part_keys = dict(
        (
            await db.execute(
                select(OwnItem.identity, OwnItem.id).where(
                    OwnItem.library_id == sid, OwnItem.kind == "artist", OwnItem.identity.in_(parts)
                )
            )
        ).all()
        if parts
        else []
    )
    for identity, identities in found.artist_parts.items():
        if identity not in artist_keys:
            continue
        kept_key = artist_keys[identity]
        for part_key_ in sorted(part_keys[i] for i in identities if i in part_keys):
            if kept_key not in chosen_artists and part_key_ in chosen_artists:
                chosen_artists[kept_key] = chosen_artists[part_key_]
            portrait, art = brought.get(kept_key, (None, None))
            other = brought.get(part_key_, (None, None))
            brought[kept_key] = (portrait or other[0], art or other[1])
    artists = [
        common(key, a.title, a.mbid, a.added)
        | {
            "name_key": normalise_artist(a.title),
            "title_sort": a.sort,
            "thumb": chosen_artists.get(key)
            or (plex_first and brought.get(key, (None, None))[0])
            or a.thumb
            or brought.get(key, (None, None))[0]
            or picked_artists.get(key),
            "art": brought.get(key, (None, None))[1],
        }
        for a in found.artists.values()
        for key in [artist_keys[a.identity]]
    ]
    albums = [
        common(album_keys[a.identity], a.title, a.mbid, a.added)
        | {
            "artist_item_key": artist_keys[a.artist],
            "other_artist_keys": [artist_keys[other] for other in a.others],
            "year": a.year,
            "released": a.released,
            "studio": a.label,
            "track_count": a.tracks,
            "title_norm": normalise_title(a.title),
            "title_sort": a.sort,
            "thumb": chosen_albums.get(album_keys[a.identity]) or a.thumb,
        }
        for a in found.albums.values()
    ]
    tracks = [
        {
            "library_id": sid,
            "item_key": track_keys[t.identity],
            "section_key": SECTION,
            "last_seen_at": started,
            "album_item_key": album_keys[t.album],
            "artist_item_key": artist_keys[t.artist],
        }
        | t.row
        | {
            "thumb": chosen_albums.get(album_keys[t.album])
            or t.row["thumb"]
            or found.albums[t.album].thumb
        }
        for t in found.tracks.values()
    ]
    # What was brought over from Plex goes on the rows here already (apply_brought below puts
    # it on the table, as it did): otherwise the rows from the files differ from the table's
    # every time, and a read with nothing new wrote the whole library again.
    facts = {
        key: (added, label, critic)
        for key, added, label, critic in await db.execute(
            select(
                BroughtFact.item_key,
                BroughtFact.added_at,
                BroughtFact.label,
                BroughtFact.critic_rating,
            ).where(BroughtFact.library_id == sid)
        )
    }

    def fact_of(row: dict[str, Any]) -> tuple[Any, ...] | None:
        return facts.get(row["item_key"])

    for made in (artists, albums, tracks):
        for row in made:
            fact = fact_of(row)
            if fact and fact[0] is not None:
                row["added_at"] = fact[0]
    for row in albums:
        fact = fact_of(row)
        if fact and (fact[1] is not None or fact[2] is not None):
            row["studio"] = row["studio"] or fact[1]
    stale = {
        model: await _store(db, model, sid, rows, started)
        for model, rows in ((Artist, artists), (Album, albums), (Track, tracks))
    }
    from humpback.own_import import apply_brought

    await apply_brought(db, sid)  # (what Plex knew that the files don't: kept apart)
    await _genres(
        db,
        sid,
        {artist_keys[a.identity]: a.genres for a in found.artists.values()}
        | {album_keys[a.identity]: a.genres for a in found.albums.values()},
    )

    # Each file's track (the copies of a track that aren't the library's: none).
    # (Only the files whose track isn't the one they had.)
    theirs = {t.file_id: track_keys[t.identity] for t in found.tracks.values()}
    had = dict(
        (
            await db.execute(
                select(MediaFile.id, MediaFile.item_key).where(MediaFile.library_id == sid)
            )
        ).all()
    )
    none = [file_id for file_id, key in had.items() if key is not None and file_id not in theirs]
    for start in range(0, len(none), CHUNK * 5):
        await db.execute(
            text("UPDATE media_files SET item_key = NULL WHERE id = ANY(:ids)"),
            {"ids": none[start : start + CHUNK * 5]},
        )
    matched = [(file_id, key) for file_id, key in theirs.items() if had.get(file_id) != key]
    for start in range(0, len(matched), CHUNK * 5):
        part = matched[start : start + CHUNK * 5]
        await db.execute(
            text(
                "UPDATE media_files f SET item_key = v.key"
                " FROM unnest(CAST(:ids AS bigint[]), CAST(:keys AS bigint[])) AS v(id, key)"
                " WHERE f.id = v.id"
            ),
            {"ids": [i for i, _ in part], "keys": [k for _, k in part]},
        )

    # What's gone: items no file stands for any more, and what hung on them. (Their keys stay
    # theirs in `own_items`, so a track that comes back is the track it was.)
    removed = 0
    for model in (Track, Album, Artist):
        # (Only what came from the music folder: what paired servers share is in a section
        # of its own, looked after by humpback.federation.shared.)
        for start in range(0, len(stale[model]), CHUNK):
            keys = stale[model][start : start + CHUNK]
            await db.execute(
                delete(ItemTag).where(ItemTag.library_id == sid, ItemTag.item_key.in_(keys))
            )
            # (What someone has on it stays: a rating and plays are kept nowhere else, and
            # the item is the same item if its file comes back.)
            await db.execute(
                delete(UserItemState).where(
                    UserItemState.library_id == sid,
                    UserItemState.item_key.in_(keys),
                    UserItemState.user_rating.is_(None),
                    UserItemState.view_count == 0,
                    UserItemState.skip_count == 0,
                )
            )
            gone = await db.execute(
                delete(model).where(
                    model.library_id == sid,
                    model.section_key == SECTION,
                    model.item_key.in_(keys),
                )
            )
            removed += int(getattr(gone, "rowcount", 0) or 0)
    section = insert(LibrarySection).values(
        library_id=sid, section_key=SECTION, title=server.name, last_owner_full_sync_at=started
    )
    await db.execute(
        section.on_conflict_do_update(
            index_elements=["library_id", "section_key"],
            set_={"title": server.name, "last_owner_full_sync_at": started},
        )
    )
    # Everyone sees it: a connection each, and what's new shown to all of them.
    for user in await db.scalars(select(User)):
        await connect(db, server, user, shown=False)
    await show(db, sid)
    # A friend's copy of what's here now hidden, and of what's gone shown again.
    from humpback.federation import shared

    await shared.hide_doubles(db, sid)
    await db.commit()
    return {
        "artists": len(artists),
        "albums": len(albums),
        "tracks": len(tracks),
        "doubles": found.doubles,
        "removed": removed,
    }


async def cover_px(db: AsyncSession) -> int:
    """The size covers are kept at (0: as they are)."""
    found = (await get_instance_value(db, SETTINGS) or {}).get("cover_px")
    return found if found in COVER_SIZES else kept.COVER_PX


# Hours between the scheduled re-scans (every file looked at): daily, weekly, monthly. (A
# re-scan of a big library takes hours, and wears disks: never more often than daily. An
# older setting, hourly or every six hours, is taken as the default.)
SCAN_EVERY = (24, 168, 720)
SCAN_EVERY_DEFAULT = 168

# A first scan is quick: the tags alone. The rest (covers, lyrics, pictures) is read once
# Get started is closed, else by the scheduled re-scan this long after.
QUICK_WAIT = dt.timedelta(minutes=30)


async def nothing_read(db: AsyncSession, library_id: int) -> bool:
    """No scan of the library's has finished yet: its first read can be a quick one. (Not "no
    file read": a first scan cut short, by Stop or a restart, has read some, and the one after
    it is still the first to build the library.)"""
    return (
        await db.scalar(
            select(FileScan.id)
            .where(
                FileScan.library_id == library_id,
                FileScan.kind == "scan",
                FileScan.status == "succeeded",
            )
            .limit(1)
        )
    ) is None


async def read_quickly(db: AsyncSession, library_id: int) -> dt.datetime | None:
    """When the files were last read, if some were read quickly (their tags alone) and
    haven't been read fully since. None: every file has been read fully."""
    some = await db.scalar(
        select(MediaFile.id)
        .where(MediaFile.library_id == library_id, MediaFile.reader < 0)
        .limit(1)
    )
    if some is None:
        return None
    last = await db.scalar(
        select(func.max(FileScan.finished_at)).where(
            FileScan.library_id == library_id,
            FileScan.kind == "scan",
            FileScan.status == "succeeded",
        )
    )
    return last or dt.datetime.now(dt.UTC)


async def scan_every(db: AsyncSession) -> int:
    """How many hours lie between the scheduled scans (of the folders scanned automatically)."""
    found = (await get_instance_value(db, SETTINGS) or {}).get("scan_every")
    return found if found in SCAN_EVERY else SCAN_EVERY_DEFAULT


async def set_scan_every(db: AsyncSession, hours: int) -> None:
    assert hours in SCAN_EVERY
    await put_instance_value(
        db, SETTINGS, (await get_instance_value(db, SETTINGS) or {}) | {"scan_every": hours}
    )


async def plex_pictures_first(db: AsyncSession) -> bool:
    """Whether an artist's picture brought over from Plex (humpback.own_import) comes before
    an artist.jpg in the music folder, when there are both. (The folder's, unless chosen.)"""
    return (await get_instance_value(db, SETTINGS) or {}).get("artist_pictures") == "plex"


async def set_artist_pictures(db: AsyncSession, first: str) -> None:
    assert first in ("folder", "plex")
    await put_instance_value(
        db, SETTINGS, (await get_instance_value(db, SETTINGS) or {}) | {"artist_pictures": first}
    )


PICTURE_PICKS = ("popular", "random", "shuffle")
# How often `shuffle` picks again: at every look, or once the time has passed.
SHUFFLES: dict[str, dt.timedelta | None] = {
    "visit": None,
    "hour": dt.timedelta(hours=1),
    "day": dt.timedelta(days=1),
    "week": dt.timedelta(weeks=1),
    "month": dt.timedelta(days=30),
}


async def picture_pick(db: AsyncSession) -> str:
    """How an artist's pictures are picked where nobody here chose them: `popular`, the one
    most chosen on other servers (then fanart.tv's most liked); `random`, one of the five
    most popular, kept until it's picked again (`picked_again`); `shuffle`, any of them,
    picked again as often as `shuffle_every` says."""
    pick = (await get_instance_value(db, SETTINGS) or {}).get("picture_pick")
    return pick if pick in PICTURE_PICKS else "popular"


async def shuffle_every(db: AsyncSession) -> str:
    every = (await get_instance_value(db, SETTINGS) or {}).get("shuffle_every")
    return every if every in SHUFFLES else "day"


async def picked_again(db: AsyncSession) -> dt.datetime | None:
    """When an admin last had every picture picked by itself picked again (None: never)."""
    at = (await get_instance_value(db, SETTINGS) or {}).get("picked_again_at")
    try:
        return dt.datetime.fromisoformat(at) if isinstance(at, str) else None
    except ValueError:
        return None


async def set_picture_pick(
    db: AsyncSession, pick: str | None = None, every: str | None = None, again: bool = False
) -> None:
    assert pick is None or pick in PICTURE_PICKS
    assert every is None or every in SHUFFLES
    now = await get_instance_value(db, SETTINGS) or {}
    if pick is not None:
        now = now | {"picture_pick": pick}
    if every is not None:
        now = now | {"shuffle_every": every}
    if again:
        now = now | {"picked_again_at": dt.datetime.now(dt.UTC).isoformat()}
    await put_instance_value(db, SETTINGS, now)


async def set_cover_px(db: AsyncSession, px: int) -> None:
    assert px in COVER_SIZES
    await put_instance_value(
        db, SETTINGS, (await get_instance_value(db, SETTINGS) or {}) | {"cover_px": px}
    )


def _keep(
    root: Path, data_dir: Path, todo: list[tuple[str, str, bool]], px: int, again: bool
) -> tuple[int, set[str]]:
    """Covers made, and the pictures kept before their size was written down beside them,
    whose size is now (their albums are measured again: kept, they read as the kept size)."""
    made, noted = 0, set()
    for sha1, path, embedded in todo:
        there = not again and kept.cover_file(data_dir, sha1).exists()
        if there and kept.original_size(data_dir, sha1) is not None:
            continue
        try:
            found = kept.embedded(root / path) if embedded else None
            data = found[0] if found else None if embedded else (root / path).read_bytes()
        except OSError, kept.PictureError:
            continue
        if data is None:
            continue
        if there:
            if kept.note_size(data_dir, data, sha1):
                noted.add(sha1)
        elif kept.keep_cover(data_dir, data, sha1, px):
            made += 1
    return made, noted


async def keep_covers(db: AsyncSession, server: Library, data_dir: Path) -> int:
    """A copy of each picture the scan found, kept for showing large, at the chosen size:
    those not kept yet, or all of them again when another size was chosen since. How many
    were made."""
    px = await cover_px(db)
    roots = await music_folders.roots(db, server)

    def whole(folder_id: int | None, path: str) -> str | None:
        return str(Path(roots[folder_id]) / path) if folder_id in roots else None

    settings = await get_instance_value(db, SETTINGS) or {}
    again = settings.get("covers_at") != px
    todo: dict[str, tuple[str, str, bool]] = {}
    for sha1, folder_id, path in await db.execute(
        select(MediaFile.cover["sha1"].astext, MediaFile.folder_id, MediaFile.path).where(
            MediaFile.library_id == server.id, MediaFile.cover.is_not(None)
        )
    ):
        if sha1 and (at := whole(folder_id, path)):
            todo.setdefault(sha1, (sha1, at, True))
    for sha1, folder_id, path in await db.execute(
        select(FolderImage.sha1, FolderImage.folder_id, FolderImage.path).where(
            FolderImage.library_id == server.id,
            FolderImage.sha1.is_not(None),
            FolderImage.error.is_(None),
        )
    ):
        if sha1 and (at := whole(folder_id, path)):
            todo.setdefault(sha1, (sha1, at, False))
    await db.commit()  # (the connection goes back while the pictures are read)
    # (Whole paths, so under no folder in particular.)
    made, noted = await asyncio.to_thread(
        _keep, Path("/"), data_dir, list(todo.values()), px, again
    )
    measured_again = [thumb(sha1) for sha1 in sorted(noted)]
    for start in range(0, len(measured_again), 1000):
        await db.execute(
            update(AlbumCover)
            .where(
                AlbumCover.library_id == server.id,
                AlbumCover.thumb.in_(measured_again[start : start + 1000]),
            )
            .values(thumb=None)
        )
    # (Only what was made: the size may have been changed meanwhile, and then they're made
    # again: `applied`.)
    latest = await get_instance_value(db, SETTINGS) or {}
    await put_instance_value(
        db, SETTINGS, latest | {"cover_px": latest.get("cover_px", px), "covers_at": px}
    )
    await db.commit()
    return made


async def applied(db: AsyncSession) -> tuple[bool, int]:
    """The settings the end of a scan applies (which artist's picture comes first, and the
    covers' size): when they're changed while it runs, it applies them again."""
    return await plex_pictures_first(db), await cover_px(db)


async def connect(
    db: AsyncSession, server: Library, user: User, *, shown: bool = True
) -> LibraryConnection:
    """The person's connection to the library, made if they have none (and, unless `shown`
    is off, the library shown to them). An admin's is the owner's: the folder is theirs to
    look after."""
    conn: LibraryConnection | None = await db.scalar(
        select(LibraryConnection).where(
            LibraryConnection.user_id == user.id, LibraryConnection.library_id == server.id
        )
    )
    if conn is not None:
        conn.is_owner = user.is_admin
        return conn
    conn = LibraryConnection(
        user_id=user.id,
        library_id=server.id,
        access_token_enc="",  # (no Plex to have a token for)
        connection_uri="",
        connection_kind=CONNECTION,
        is_owner=user.is_admin,
        music_section_keys=[SECTION],
        last_connected_at=dt.datetime.now(dt.UTC),
    )
    conn.server = server
    db.add(conn)
    await db.flush()
    if shown:
        await show(db, server.id, user.id)
    return conn


async def connected(db: AsyncSession, library_id: int, user_id: int) -> bool:
    return (
        await db.scalar(
            select(LibraryConnection.id).where(
                LibraryConnection.library_id == library_id, LibraryConnection.user_id == user_id
            )
        )
    ) is not None


async def show(db: AsyncSession, library_id: int, user_id: int | None = None) -> None:
    """Every item of the library shown to everyone connected to it (or to one of them): a
    row of theirs for each item they've none for yet. (The music folder's items: what a
    paired server shares is shown to those it's shared with, humpback.federation.shared.
    One of those that the folder now has too becomes everyone's here.)"""
    for table, kind in (("artists", "artist"), ("albums", "album"), ("tracks", "track")):
        await db.execute(
            text(
                f"""
                INSERT INTO user_item_state
                    (user_id, library_id, item_key, item_type, section_key, view_count,
                     skip_count, seen_at)
                SELECT us.user_id, i.library_id, i.item_key, :kind, i.section_key, 0, 0, now()
                FROM {table} i
                JOIN library_connections us ON us.library_id = i.library_id
                WHERE i.library_id = :sid
                  AND i.section_key = :section
                  AND (CAST(:uid AS integer) IS NULL OR us.user_id = :uid)
                ON CONFLICT (user_id, library_id, item_key) DO UPDATE
                    SET section_key = EXCLUDED.section_key
                    WHERE user_item_state.section_key <> EXCLUDED.section_key
                """  # noqa: S608 - (the table is one of the three named here)
            ),
            {"sid": library_id, "uid": user_id, "kind": kind, "section": SECTION},
        )


async def counts(db: AsyncSession, library_id: int) -> dict[str, int]:
    out = {}
    for name, model in (("artists", Artist), ("albums", Album), ("tracks", Track)):
        out[name] = (
            await db.scalar(
                select(func.count())
                .select_from(model)
                .where(model.library_id == library_id, model.section_key == SECTION)
            )
            or 0
        )
    return out
