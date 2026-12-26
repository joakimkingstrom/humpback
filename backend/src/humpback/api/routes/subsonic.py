"""The Subsonic API, at /rest: a library of Humpback's own for other people's apps
(humpback.subsonic says what it is and how its ids and stars work).

Every method is one address, /rest/<method> (or <method>.view), asked with GET or a form
POST, and answered in the protocol's envelope, as XML unless `f=json` asks otherwise. An
error is an answer too (HTTP 200, status "failed"). Who's asking is in the request itself,
each time: the name and a password made for the app, or that password alone as an API key.

What Humpback has no such thing as (podcasts, internet radio, bookmarks, shares, the
jukebox) answers empty where an empty list is an honest answer, and "not here" otherwise.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import (
    app_passwords,
    own_library,
    own_playlists,
    own_plays,
    sharing,
    sonic_file,
    work_pool,
)
from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep
from humpback.api.middleware import RateLimiter
from humpback.api.ratelimit import _client_key
from humpback.api.routes import shared_libraries
from humpback.api.routes import sharing as sharing_routes
from humpback.api.routes.auth import load_preferences
from humpback.api.routes.player import stream_converted, stream_file, track_lyrics
from humpback.api.routes.previews import visible_track
from humpback.config import Settings
from humpback.db import release
from humpback.db.models import (
    Album,
    AppPlayQueue,
    Artist,
    Bookmark,
    FileScan,
    ItemTag,
    LibraryConnection,
    OwnPlaylist,
    OwnQueue,
    ShareLink,
    Tag,
    Track,
    TrackAnalysis,
    User,
    UserItemState,
)
from humpback.db.models.base import utcnow
from humpback.errors import LibraryError
from humpback.history.duplicates import mark_duplicates
from humpback.library.queries import (
    ARTICLES,
    artist_sort_name,
    by_artist,
    like_pattern,
    long_enough,
)
from humpback.library_client import FULL, LibraryClient
from humpback.own_plays import Where
from humpback.player import transcode
from humpback.player.guest_dj import evenly
from humpback.player.own_ears import KIND, OwnEars
from humpback.plex.server import client_for
from humpback.ratings import scale as rating_scale
from humpback.ratings.service import NotRateable, set_rating
from humpback.security.crypto import DecryptionError, TokenCipher, token_cipher
from humpback.server_stats import playing as live_playing
from humpback.subsonic import shapes
from humpback.subsonic.respond import Failed, answer
from humpback.subsonic.shapes import Reader, ident, parse, sort_key, stamp

log = logging.getLogger(__name__)
router = APIRouter(prefix="/rest", include_in_schema=False)

EXTENSIONS = [
    {"name": "apiKeyAuthentication", "versions": [1]},
    {"name": "formPost", "versions": [1]},
    {"name": "indexBasedQueue", "versions": [1]},
    {"name": "songLyrics", "versions": [1]},
    {"name": "sonicSimilarity", "versions": [1]},
]
WRONG_TRIES = 30  # wrong sign-ins from one address...
WRONG_WINDOW = 300.0  # ...in this many seconds, and it waits
MOST = 500  # of anything, in one answer
BITRATES = (96, 128, 192, 256, 320)


@dataclass
class Call:
    request: Request
    db: AsyncSession
    settings: Settings
    http: httpx.AsyncClient
    params: dict[str, list[str]]
    user: User
    conn: LibraryConnection
    cipher: TokenCipher

    @property
    def reader(self) -> Reader:
        return Reader(
            self.db, self.conn, self.user.id, rating_scale.of(self.user.preferences).starred_at
        )

    @property
    def library_id(self) -> int:
        return self.conn.library_id

    def get(self, name: str) -> str | None:
        found = self.params.get(name)
        return found[0] if found else None

    def need(self, name: str) -> str:
        value = self.get(name)
        if value is None or value == "":
            raise Failed(10, f"Required parameter is missing: {name}")
        return value

    def every(self, name: str) -> list[str]:
        return self.params.get(name, [])

    def number(self, name: str, default: int, most: int | None = None) -> int:
        value = self.get(name)
        try:
            n = int(value) if value not in (None, "") else default
        except ValueError as exc:
            raise Failed(10, f"{name} is a number") from exc
        n = max(0, n)
        return min(n, most) if most is not None else n

    def year(self, name: str) -> int | None:
        value = self.get(name)
        return int(value) if value and value.lstrip("-").isdigit() else None


Handler = Callable[[Call], Awaitable[dict[str, Any] | Response | None]]
METHODS: dict[str, Handler] = {}


def method(*names: str) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        for name in names:
            METHODS[name] = handler
        return handler

    return register


# --- who's asking ---------------------------------------------------------------------------


async def _who(
    request: Request, db: AsyncSession, cipher: TokenCipher, params: dict[str, list[str]]
) -> User:
    def one(name: str) -> str | None:
        return params[name][0] if params.get(name) else None

    limiter: RateLimiter = request.app.state.rate_limiter
    address = _client_key(request)
    if limiter.full("subsonic-auth", address, limit=WRONG_TRIES, window=WRONG_WINDOW):
        raise Failed(40, "Too many wrong tries: wait a few minutes.")
    name, key = one("u"), one("apiKey")
    user: User | None
    if key is not None:
        if name is not None:
            raise Failed(43, "Send the API key without a user name.")
        user, wrong = await app_passwords.by_key(db, key), Failed(44, "Invalid API key.")
    elif name is None:
        raise Failed(10, "Required parameter is missing: u")
    else:
        wrong = Failed(
            40, "Wrong user name or password. The password is one made for the app in Humpback."
        )
        token, salt, password = one("t"), one("s"), one("p")
        if token is not None and salt is not None:
            user = await app_passwords.by_token(db, cipher, name, token, salt)
        elif password is not None:
            if password.startswith("enc:"):
                try:
                    password = bytes.fromhex(password[4:]).decode()
                except ValueError as exc:
                    raise wrong from exc
            user = await app_passwords.by_password(db, name, password)
        else:
            raise Failed(10, "Required parameter is missing: t and s, p or apiKey")
    if user is None:
        limiter.hit("subsonic-auth", address, limit=WRONG_TRIES, window=WRONG_WINDOW)
        raise wrong
    return user


async def _connection(db: AsyncSession, user: User) -> LibraryConnection:
    """The person's connection to the library of Humpback's own: what other apps see."""
    own = await own_library.find(db)
    if own is None:
        raise Failed(0, "Humpback has no music folder set up yet: there's nothing to play.")
    conn: LibraryConnection | None = await db.scalar(
        select(LibraryConnection).where(
            LibraryConnection.user_id == user.id, LibraryConnection.library_id == own.id
        )
    )
    if conn is None:  # (someone who came after its last scan)
        conn = await own_library.connect(db, own, user)
        await db.commit()
    return conn


async def _params(request: Request) -> dict[str, list[str]]:
    params: dict[str, list[str]] = {}
    pairs = list(request.query_params.multi_items())
    form = "application/x-www-form-urlencoded"
    if request.method == "POST" and request.headers.get("content-type", "").startswith(form):
        body = (await request.body())[: 1024 * 1024].decode("utf-8", "replace")
        pairs += parse_qsl(body, keep_blank_values=True)
    for name, value in pairs:
        params.setdefault(name, []).append(value)
    return params


@router.api_route("/{name}", methods=["GET", "POST", "HEAD"])
async def call(
    name: str, request: Request, db: DbDep, settings: SettingsDep, http: HttpDep, cipher: CipherDep
) -> Response:
    params = await _params(request)
    fmt = params.get("f", [None])[0]
    callback = params.get("callback", [None])[0]
    name = name.removesuffix(".view")
    try:
        if name == "getOpenSubsonicExtensions":  # (the one anybody may ask)
            return answer({"openSubsonicExtensions": EXTENSIONS}, fmt, callback)
        handler = METHODS.get(name)
        user = await _who(request, db, cipher, params)
        if handler is None:
            raise Failed(0, f"Humpback doesn't do {name}.")
        conn = await _connection(db, user)
        out = await handler(Call(request, db, settings, http, params, user, conn, cipher))
    except Failed as failed:
        return answer(None, fmt, callback, failed)
    except HTTPException as exc:
        return answer(None, fmt, callback, Failed(70 if exc.status_code == 404 else 0, exc.detail))
    except LibraryError as exc:
        code = 70 if exc.status == 404 else 0
        return answer(None, fmt, callback, Failed(code, exc.message))
    return out if isinstance(out, Response) else answer(out, fmt, callback)


# --- the system -----------------------------------------------------------------------------


@method("ping")
async def ping(c: Call) -> None:
    return None


@method("getLicense")
async def licence(c: Call) -> dict[str, Any]:
    return {"license": {"valid": True}}


@method("tokenInfo")
async def token_info(c: Call) -> dict[str, Any]:
    return {"tokenInfo": {"username": c.user.username}}


@method("getUser")
async def the_user(c: Call) -> dict[str, Any]:
    return {
        "user": {
            "username": c.user.username,
            "email": c.user.email,
            "scrobblingEnabled": True,
            "adminRole": c.user.is_admin,
            "settingsRole": False,
            "downloadRole": True,
            "uploadRole": False,
            "playlistRole": True,
            "coverArtRole": False,
            "commentRole": False,
            "podcastRole": False,
            "streamRole": True,
            "jukeboxRole": False,
            "shareRole": False,
            "videoConversionRole": False,
            "folder": [1],
        }
    }


@method("getMusicFolders")
async def music_folders(c: Call) -> dict[str, Any]:
    return {"musicFolders": {"musicFolder": [{"id": 1, "name": c.conn.server.name}]}}


@method("getScanStatus")
async def scan_status(c: Call) -> dict[str, Any]:
    scanning = await c.db.scalar(
        select(FileScan.id).where(
            FileScan.library_id == c.library_id,
            FileScan.kind == "scan",
            FileScan.status.in_(("queued", "running")),
        )
    )
    count = await c.db.scalar(
        select(func.count()).select_from(Track).where(Track.library_id == c.library_id)
    )
    return {"scanStatus": {"scanning": scanning is not None, "count": int(count or 0)}}


@method("getNowPlaying")
async def now_playing(c: Call) -> dict[str, Any]:
    return {"nowPlaying": {}}


@method("getPodcasts", "getNewestPodcasts")
async def podcasts(c: Call) -> dict[str, Any]:
    return {"podcasts": {}}


@method("getInternetRadioStations")
async def radio_stations(c: Call) -> dict[str, Any]:
    return {"internetRadioStations": {}}


# --- browsing -------------------------------------------------------------------------------


def _ignored(c: Call) -> bool:
    """Whether the person files artists without their articles ("The Beatles" under B)."""
    return load_preferences(c.user).ignore_articles


def _ignored_articles(c: Call) -> str:
    """The articles skipped, as the protocol lists them (for apps that sort for themselves)."""
    return " ".join(a.capitalize() for a in ARTICLES) if _ignored(c) else ""


async def _every_artist(c: Call) -> list[dict[str, Any]]:
    query, _ = shapes.artist_select(c.reader)
    order = func.lower(artist_sort_name(_ignored(c)))
    return await shapes.artists(c.reader, query.order_by(order, Artist.item_key))


@method("getArtists")
async def get_artists(c: Call) -> dict[str, Any]:
    return {
        "artists": {
            "ignoredArticles": _ignored_articles(c),
            "index": shapes.index(await _every_artist(c), _ignored(c)),
        }
    }


@method("getIndexes")
async def get_indexes(c: Call) -> dict[str, Any]:
    changed = await c.db.scalar(
        select(func.max(Artist.last_seen_at)).where(Artist.library_id == c.library_id)
    )
    return {
        "indexes": {
            "ignoredArticles": _ignored_articles(c),
            "lastModified": int(changed.timestamp() * 1000) if changed else 0,
            "index": shapes.index(await _every_artist(c), _ignored(c)),
        }
    }


async def _artist(c: Call, key: int) -> dict[str, Any]:
    query, _ = shapes.artist_select(c.reader)
    found = await shapes.artists(c.reader, query.where(Artist.item_key == key))
    if not found:
        raise Failed(70, "No such artist")
    return found[0]


async def _albums_of(c: Call, key: int) -> list[dict[str, Any]]:
    query, _ = shapes.album_select(c.reader)
    return await shapes.albums(
        c.reader,
        query.where(by_artist(key)).order_by(
            Album.year.nulls_last(), sort_key(Album), Album.item_key
        ),
    )


async def _album(c: Call, key: int) -> dict[str, Any]:
    query, _ = shapes.album_select(c.reader)
    found = await shapes.albums(c.reader, query.where(Album.item_key == key))
    if not found:
        raise Failed(70, "No such album")
    return found[0]


async def _songs_of(c: Call, album_key: int) -> list[dict[str, Any]]:
    query, _ = shapes.song_select(c.reader)
    return await shapes.songs(
        c.reader,
        query.where(Track.album_item_key == album_key).order_by(
            Track.disc.nulls_first(), Track.number.nulls_last(), Track.title, Track.item_key
        ),
    )


async def _song(c: Call, key: int) -> dict[str, Any]:
    found = await shapes.songs_by_keys(c.reader, [key])
    if not found:
        raise Failed(70, "No such track")
    return found[0]


@method("getArtist")
async def get_artist(c: Call) -> dict[str, Any]:
    _, key = parse(c.need("id"), "artist")
    return {"artist": {**await _artist(c, key), "album": await _albums_of(c, key)}}


@method("getAlbum")
async def get_album(c: Call) -> dict[str, Any]:
    _, key = parse(c.need("id"), "album")
    return {"album": {**await _album(c, key), "song": await _songs_of(c, key)}}


@method("getSong")
async def get_song(c: Call) -> dict[str, Any]:
    _, key = parse(c.need("id"), "track")
    return {"song": await _song(c, key)}


@method("getMusicDirectory")
async def music_directory(c: Call) -> dict[str, Any]:
    """The older, folder way of browsing: an artist is a folder of albums, an album one of
    tracks."""
    kind, key = parse(c.need("id"), "artist", "album")
    if kind == "artist":
        artist = await _artist(c, key)
        return {
            "directory": {
                "id": artist["id"],
                "name": artist["name"],
                "child": await _albums_of(c, key),
            }
        }
    album = await _album(c, key)
    return {
        "directory": {
            "id": album["id"],
            "parent": album["parent"],
            "name": album["name"],
            "child": await _songs_of(c, key),
        }
    }


@method("getGenres")
async def get_genres(c: Call) -> dict[str, Any]:
    rows = await c.db.execute(
        select(Tag.name, func.count(Album.item_key.distinct()), func.count(Track.item_key))
        .join(ItemTag, ItemTag.tag_id == Tag.id)
        .join(
            Album,
            (Album.library_id == ItemTag.library_id) & (Album.item_key == ItemTag.item_key),
        )
        .outerjoin(
            Track,
            (Track.library_id == Album.library_id) & (Track.album_item_key == Album.item_key),
        )
        .where(Tag.library_id == c.library_id, Tag.kind == "genre")
        .group_by(Tag.name)
        .order_by(func.lower(Tag.name))
    )
    return {
        "genres": {
            "genre": [
                {"value": name, "albumCount": int(n_albums), "songCount": int(n_songs)}
                for name, n_albums, n_songs in rows
            ]
        }
    }


@method("getArtistInfo", "getArtistInfo2")
async def artist_info(c: Call) -> dict[str, Any]:
    kind, key = parse(c.need("id"))
    artist = await c.db.get(Artist, (c.library_id, key)) if kind == "artist" else None
    info = {
        "biography": artist.summary if artist else None,
        "musicBrainzId": artist.mbid if artist else None,
    }
    return {"artistInfo": info, "artistInfo2": info}


@method("getAlbumInfo", "getAlbumInfo2")
async def album_info(c: Call) -> dict[str, Any]:
    kind, key = parse(c.need("id"))
    album = await c.db.get(Album, (c.library_id, key)) if kind == "album" else None
    return {
        "albumInfo": {
            "notes": album.summary if album else None,
            "musicBrainzId": album.mbid if album else None,
        }
    }


# --- lists ----------------------------------------------------------------------------------


@method("getAlbumList", "getAlbumList2")
async def album_list(c: Call) -> dict[str, Any]:
    kind = c.need("type")
    query, state = shapes.album_select(c.reader)
    plays = func.greatest(state.view_count, state.listens)
    if kind == "random":
        query = query.order_by(func.random())
    elif kind == "newest":
        query = query.order_by(Album.added_at.desc().nulls_last(), Album.item_key.desc())
    elif kind == "highest":
        query = query.where(state.user_rating.is_not(None)).order_by(
            state.user_rating.desc(), sort_key(Album), Album.item_key
        )
    elif kind == "frequent":
        query = query.where(plays > 0).order_by(plays.desc(), Album.item_key)
    elif kind == "recent":
        query = query.where(state.last_viewed_at.is_not(None)).order_by(
            state.last_viewed_at.desc(), Album.item_key
        )
    elif kind == "alphabeticalByName":
        query = query.order_by(sort_key(Album), Album.item_key)
    elif kind == "alphabeticalByArtist":
        query = query.order_by(sort_key(Artist), sort_key(Album), Album.item_key)
    elif kind == "starred":
        query = query.where(state.user_rating >= c.reader.star).order_by(
            state.last_rated_at.desc().nulls_last(), Album.item_key
        )
    elif kind == "byYear":
        first, last = int(c.need("fromYear")), int(c.need("toYear"))
        query = query.where(Album.year.between(min(first, last), max(first, last)))
        year = Album.year if first <= last else Album.year.desc()
        query = query.order_by(year, sort_key(Album), Album.item_key)
    elif kind == "byGenre":
        has = shapes.tagged(c.library_id, c.need("genre"))
        query = query.where(Album.item_key.in_(has) | Album.artist_item_key.in_(has)).order_by(
            sort_key(Album), Album.item_key
        )
    else:
        raise Failed(0, f"Humpback has no album list called {kind}.")
    found = await shapes.albums(
        c.reader, query.limit(c.number("size", 10, MOST)).offset(c.number("offset", 0))
    )
    return {"albumList": {"album": found}, "albumList2": {"album": found}}


def _in_genre(c: Call, query: Any) -> Any:
    genre = c.get("genre")
    if not genre:
        return query
    has = shapes.tagged(c.library_id, genre)
    return query.where(Track.album_item_key.in_(has) | Track.artist_item_key.in_(has))


@method("getRandomSongs")
async def random_songs(c: Call) -> dict[str, Any]:
    query, _ = shapes.song_select(c.reader)
    query = _in_genre(c, query).where(long_enough())
    if (first := c.year("fromYear")) is not None:
        query = query.where(Album.year >= first)
    if (last := c.year("toYear")) is not None:
        query = query.where(Album.year <= last)
    found = await shapes.songs(
        c.reader, query.order_by(func.random()).limit(c.number("size", 10, MOST))
    )
    return {"randomSongs": {"song": found}}


@method("getSongsByGenre")
async def songs_by_genre(c: Call) -> dict[str, Any]:
    c.need("genre")
    query, _ = shapes.song_select(c.reader)
    query = _in_genre(c, query).order_by(sort_key(Track), Track.item_key)
    found = await shapes.songs(
        c.reader, query.limit(c.number("count", 10, MOST)).offset(c.number("offset", 0))
    )
    return {"songsByGenre": {"song": found}}


@method("getStarred", "getStarred2")
async def starred(c: Call) -> dict[str, Any]:
    r = c.reader
    artists_q, a_state = shapes.artist_select(r)
    albums_q, b_state = shapes.album_select(r)
    songs_q, s_state = shapes.song_select(r)
    found = {
        "artist": await shapes.artists(
            r, artists_q.where(a_state.user_rating >= r.star).order_by(sort_key(Artist))
        ),
        "album": await shapes.albums(
            r, albums_q.where(b_state.user_rating >= r.star).order_by(sort_key(Album))
        ),
        "song": await shapes.songs(
            r,
            songs_q.where(s_state.user_rating >= r.star).order_by(
                s_state.last_rated_at.desc().nulls_last(), Track.item_key
            ),
        ),
    }
    return {"starred": found, "starred2": found}


@method("getTopSongs")
async def top_songs(c: Call) -> dict[str, Any]:
    """An artist's tracks, the most played first (the person's own plays, then how well
    known the track is)."""
    name = c.need("artist")
    query, state = shapes.song_select(c.reader)
    query = query.where(func.lower(Artist.title) == name.lower()).order_by(
        func.greatest(state.view_count, state.listens).desc(),
        Track.popularity.desc().nulls_last(),
        Track.item_key,
    )
    return {
        "topSongs": {"song": await shapes.songs(c.reader, query.limit(c.number("count", 50, MOST)))}
    }


# --- search ---------------------------------------------------------------------------------


def _matching(query: Any, text: str, *columns: Any) -> Any:
    """Every word of what was typed is somewhere in the names."""
    words = text.replace('"', " ").replace("*", " ").split()
    names = func.concat_ws(" ", *columns)
    for word in words[:8]:
        query = query.where(names.ilike(like_pattern(word), escape="\\"))
    return query


@method("search2", "search3")
async def search(c: Call) -> dict[str, Any]:
    """Artists, albums and tracks by name. With nothing typed it's everything, in pages:
    how an app that keeps its own copy of the library reads it all."""
    text = c.get("query") or ""
    r = c.reader
    artists_q, _ = shapes.artist_select(r)
    albums_q, _ = shapes.album_select(r)
    songs_q, _ = shapes.song_select(r)
    found = {
        "artist": await shapes.artists(
            r,
            _matching(artists_q, text, Artist.title)
            .order_by(sort_key(Artist), Artist.item_key)
            .limit(c.number("artistCount", 20, MOST))
            .offset(c.number("artistOffset", 0)),
        ),
        "album": await shapes.albums(
            r,
            _matching(albums_q, text, Album.title, Artist.title)
            .order_by(sort_key(Album), Album.item_key)
            .limit(c.number("albumCount", 20, MOST))
            .offset(c.number("albumOffset", 0)),
        ),
        "song": await shapes.songs(
            r,
            _matching(songs_q, text, Track.title, Track.original_title, Artist.title, Album.title)
            .order_by(sort_key(Track), Track.item_key)
            .limit(c.number("songCount", 20, MOST))
            .offset(c.number("songOffset", 0)),
        ),
    }
    return {"searchResult2": found, "searchResult3": found}


# --- what sounds alike (Humpback's own analysis) -------------------------------------------


async def _a_track(c: Call, value: str) -> int | None:
    """The track an id stands for: itself, or one of the artist's or the album's."""
    kind, key = parse(value, "track", "album", "artist")
    if kind == "track":
        return key
    column = Track.album_item_key if kind == "album" else Track.artist_item_key
    found: int | None = await c.db.scalar(
        select(Track.item_key)
        .join(
            TrackAnalysis,
            (TrackAnalysis.library_id == Track.library_id)
            & (TrackAnalysis.item_key == Track.item_key),
        )
        .where(Track.library_id == c.library_id, column == key)
        .order_by(func.random())
        .limit(1)
    )
    return found


async def _alike(c: Call, key: int, count: int) -> list[tuple[int, float]]:
    near = await sonic_file.sounds_like(
        c.db, c.settings.data_dir, c.library_id, key, KIND, max(1, count) * 2 + 10
    )
    # (Apps make their radios of these: no skits and the like. Hence more than asked for.)
    long = set(
        await c.db.scalars(
            select(Track.item_key).where(
                Track.library_id == c.library_id,
                Track.item_key.in_([k for k, _ in near]),
                long_enough(),
            )
        )
    )
    return [(k, score) for k, score in near if k in long][: max(1, count)]


@method("getSimilarSongs", "getSimilarSongs2")
async def similar_songs(c: Call) -> dict[str, Any]:
    key = await _a_track(c, c.need("id"))
    alike = await _alike(c, key, c.number("count", 50, MOST)) if key is not None else []
    found = await shapes.songs_by_keys(c.reader, [k for k, _ in alike])
    return {"similarSongs": {"song": found}, "similarSongs2": {"song": found}}


def _matches(found: list[dict[str, Any]], scores: dict[str, float]) -> dict[str, Any]:
    return {
        "sonicMatch": [
            {"entry": song, "similarity": round(min(1.0, max(0.0, scores[song["id"]])), 4)}
            for song in found
        ]
    }


@method("getSonicSimilarTracks")
async def sonic_similar(c: Call) -> dict[str, Any]:
    _, key = parse(c.need("id"), "track")
    alike = await _alike(c, key, c.number("count", 10, MOST))
    found = await shapes.songs_by_keys(c.reader, [k for k, _ in alike])
    return _matches(found, {f"tr-{k}": score for k, score in alike})


@method("findSonicPath")
async def sonic_path(c: Call) -> dict[str, Any]:
    """The tracks on the way from one to another by what they sound like, the two included: each
    with how much it sounds like the first."""
    _, start = parse(c.need("startSongId"), "track")
    _, end = parse(c.need("endSongId"), "track")
    count = max(2, c.number("count", 25, MOST))
    way = await OwnEars(c.db, c.settings.data_dir, c.library_id, c.user.id).path(start, end)
    if way is None:
        raise Failed(70, "Humpback hasn't analysed both of those tracks' sound (yet).")
    keys = [start, *evenly(way, count - 2), end]
    audio = dict(
        (
            await c.db.execute(
                select(TrackAnalysis.item_key, TrackAnalysis.audio_id).where(
                    TrackAnalysis.library_id == c.library_id, TrackAnalysis.item_key.in_(keys)
                )
            )
        ).all()
    )
    # (In a process of its own: see humpback.work_pool. Too slow, and none are scored.)
    try:
        numbers = await work_pool.quick(
            sonic_file.vectors, c.settings.data_dir, KIND, list(audio.values())
        )
    except work_pool.Unanswered:
        numbers = {}
    first = numbers.get(audio.get(start, ""))
    scores = {}
    for key in keys:
        other = numbers.get(audio.get(key, ""))
        scores[f"tr-{key}"] = (
            float(first @ other) if first is not None and other is not None else 0.0
        )
    return _matches(await shapes.songs_by_keys(c.reader, keys), scores)


# --- playlists ------------------------------------------------------------------------------


async def _playlist(c: Call, row: OwnPlaylist, entries: bool = False) -> dict[str, Any]:
    keys = await own_playlists.track_keys(c.db, c.library_id, c.user.id, row.id)
    songs = await shapes.songs_by_keys(c.reader, keys) if entries else None
    length = await c.db.scalar(
        select(func.sum(Track.duration_ms)).where(
            Track.library_id == c.library_id, Track.item_key.in_(keys)
        )
    )
    return {
        "id": ident("pl", row.id),
        "name": row.title,
        "comment": row.summary,
        "owner": c.user.username,
        "public": False,
        "songCount": len(keys),
        "duration": round(int(length or 0) / 1000),
        "created": stamp(row.created_at),
        "changed": stamp(row.updated_at),
        "coverArt": ident("pl", row.id) if row.pictured_at else None,
        "entry": songs,
    }


async def _my_playlist(c: Call, key: int) -> OwnPlaylist:
    row: OwnPlaylist | None = await c.db.scalar(
        select(OwnPlaylist).where(
            OwnPlaylist.id == key,
            OwnPlaylist.library_id == c.library_id,
            OwnPlaylist.user_id == c.user.id,
        )
    )
    if row is None:
        raise Failed(70, "No such playlist")
    return row


def _tracks(values: list[str]) -> list[int]:
    return [parse(value, "track")[1] for value in values]


@method("getPlaylists")
async def get_playlists(c: Call) -> dict[str, Any]:
    rows = await c.db.scalars(
        select(OwnPlaylist)
        .where(OwnPlaylist.library_id == c.library_id, OwnPlaylist.user_id == c.user.id)
        .order_by(func.lower(OwnPlaylist.title))
    )
    return {"playlists": {"playlist": [await _playlist(c, row) for row in rows.all()]}}


@method("getPlaylist")
async def get_playlist(c: Call) -> dict[str, Any]:
    _, key = parse(c.need("id"), "playlist")
    return {"playlist": await _playlist(c, await _my_playlist(c, key), entries=True)}


@method("createPlaylist")
async def create_playlist(c: Call) -> dict[str, Any]:
    """A new playlist of these tracks; or, with a playlist's id, that one with these in
    place of what it had."""
    keys = _tracks(c.every("songId"))
    if existing := c.get("playlistId"):
        _, key = parse(existing, "playlist")
        await own_playlists.clear(c.db, c.library_id, c.user.id, key)
        await own_playlists.add(c.db, c.library_id, c.user.id, key, keys)
        if name := c.get("name"):
            row = await _my_playlist(c, key)
            await own_playlists.rename(c.db, c.library_id, c.user.id, key, name, row.summary)
    else:
        key = await own_playlists.create(c.db, c.library_id, c.user.id, c.need("name"), keys)
    await c.db.commit()
    return {"playlist": await _playlist(c, await _my_playlist(c, key), entries=True)}


@method("updatePlaylist")
async def update_playlist(c: Call) -> None:
    _, key = parse(c.need("playlistId"), "playlist")
    row = await _my_playlist(c, key)
    name, comment = c.get("name"), c.get("comment")
    if name is not None or comment is not None:
        await own_playlists.rename(
            c.db,
            c.library_id,
            c.user.id,
            key,
            name or row.title,
            comment if comment is not None else row.summary,
        )
    gone = {int(i) for i in c.every("songIndexToRemove") if i.isdigit()}
    added = _tracks(c.every("songIdToAdd"))
    if gone or added:
        kept = [int(k) for i, k in enumerate(row.track_keys) if i not in gone]
        await own_playlists.clear(c.db, c.library_id, c.user.id, key)
        await own_playlists.add(c.db, c.library_id, c.user.id, key, [*kept, *added])
    await c.db.commit()


@method("deletePlaylist")
async def delete_playlist(c: Call) -> None:
    _, key = parse(c.need("id"), "playlist")
    await own_playlists.delete(c.db, c.library_id, c.user.id, key, c.settings.data_dir)
    await c.db.commit()


# --- the play queue, bookmarks and shares -------------------------------------------------------


async def _the_queue(c: Call) -> tuple[list[int], int | None, int, dt.datetime, str] | None:
    """The queue to carry on with: the one an app saved, or the one last played in Humpback's
    own player if that's newer. Its tracks, which is playing (an index), how far into it, when
    and by what. None: neither."""
    saved = await c.db.get(AppPlayQueue, (c.user.id, c.library_id))
    own = await c.db.scalar(
        select(OwnQueue)
        .where(OwnQueue.user_id == c.user.id, OwnQueue.library_id == c.library_id)
        .order_by(OwnQueue.used_at.desc())
        .limit(1)
    )
    if own is not None and own.items and (saved is None or own.used_at > saved.changed_at):
        playing = own.playing or {}
        item = playing.get("item", own.selected_item_id)
        ids = [int(i) for i, _ in own.items]
        at = ids.index(item) if item in ids else None
        position = int(playing.get("at_ms") or 0) if at is not None else 0
        return [int(t) for _, t in own.items], at, position, own.used_at, "Humpback"
    if saved is None:
        return None
    keys = [int(k) for k in saved.item_keys]
    return keys, saved.current, saved.position_ms, saved.changed_at, saved.changed_by or ""


async def _queue_answer(c: Call, by_index: bool) -> dict[str, Any] | None:
    found = await _the_queue(c)
    if found is None:
        return None  # (none saved: the protocol's answer for that is an empty one)
    keys, at, position, changed, by = found
    songs = await shapes.songs_by_keys(c.reader, keys)
    # (Tracks gone since are left out: the playing one is found again among the rest.)
    seen = {song["id"] for song in songs}
    if at is not None and 0 <= at < len(keys) and f"tr-{keys[at]}" in seen:
        at = sum(1 for k in keys[:at] if f"tr-{k}" in seen)
    else:
        at = None
    out: dict[str, Any] = {
        "entry": songs,
        "position": position if at is not None else 0,
        "username": c.user.username,
        "changed": stamp(changed),
        "changedBy": by,
    }
    if by_index:
        out["currentIndex"] = at
        return {"playQueueByIndex": out}
    out["current"] = songs[at]["id"] if at is not None else None
    return {"playQueue": out}


async def _save_queue(c: Call, keys: list[int], at: int | None) -> None:
    position = c.number("position", 0)
    if not keys:  # (an empty queue: what was saved is let go)
        saved = await c.db.get(AppPlayQueue, (c.user.id, c.library_id))
        if saved is not None:
            await c.db.delete(saved)
        await c.db.commit()
        return
    if at is not None and not 0 <= at < len(keys):
        raise Failed(10, "currentIndex is outside the queue")
    row = await c.db.get(AppPlayQueue, (c.user.id, c.library_id))
    if row is None:
        row = AppPlayQueue(user_id=c.user.id, library_id=c.library_id)
        c.db.add(row)
    row.item_keys = keys
    row.current = at
    row.position_ms = position
    row.changed_by = (c.get("c") or "")[:100] or None
    row.changed_at = utcnow()
    await c.db.commit()


@method("getPlayQueue")
async def play_queue(c: Call) -> dict[str, Any] | None:
    return await _queue_answer(c, by_index=False)


@method("getPlayQueueByIndex")
async def play_queue_by_index(c: Call) -> dict[str, Any] | None:
    return await _queue_answer(c, by_index=True)


@method("savePlayQueue")
async def save_play_queue(c: Call) -> None:
    keys = _tracks(c.every("id"))
    current = c.get("current")
    at = None
    if current and keys:
        playing = parse(current, "track")[1]
        if playing not in keys:
            raise Failed(10, "current isn't in the queue")
        at = keys.index(playing)
    await _save_queue(c, keys, at)


@method("savePlayQueueByIndex")
async def save_play_queue_by_index(c: Call) -> None:
    keys = _tracks(c.every("id"))
    index = c.get("currentIndex")
    await _save_queue(c, keys, c.number("currentIndex", 0) if index not in (None, "") else None)


@method("getBookmarks")
async def bookmarks(c: Call) -> dict[str, Any]:
    rows = list(
        await c.db.scalars(
            select(Bookmark)
            .where(Bookmark.user_id == c.user.id, Bookmark.library_id == c.library_id)
            .order_by(Bookmark.changed_at.desc())
        )
    )
    songs = {s["id"]: s for s in await shapes.songs_by_keys(c.reader, [r.item_key for r in rows])}
    return {
        "bookmarks": {
            "bookmark": [
                {
                    "position": row.position_ms,
                    "username": c.user.username,
                    "comment": row.comment,
                    "created": stamp(row.created_at),
                    "changed": stamp(row.changed_at),
                    "entry": songs[f"tr-{row.item_key}"],
                }
                for row in rows
                if f"tr-{row.item_key}" in songs
            ]
        }
    }


@method("createBookmark")
async def create_bookmark(c: Call) -> None:
    """A place in a track to come back to (one a track: a new one takes its place)."""
    _, key = parse(c.need("id"), "track")
    await _song(c, key)  # (one the person can see)
    position = c.number("position", 0)
    row = await c.db.get(Bookmark, (c.user.id, c.library_id, key))
    if row is None:
        row = Bookmark(user_id=c.user.id, library_id=c.library_id, item_key=key)
        c.db.add(row)
    row.position_ms = position
    row.comment = c.get("comment") or None
    row.changed_at = utcnow()
    await c.db.commit()


@method("deleteBookmark")
async def delete_bookmark(c: Call) -> None:
    _, key = parse(c.need("id"), "track")
    row = await c.db.get(Bookmark, (c.user.id, c.library_id, key))
    if row is not None:
        await c.db.delete(row)
        await c.db.commit()


def _expiry(c: Call) -> dt.datetime | None:
    """`expires` (milliseconds since 1970), or None: never."""
    ms = c.number("expires", 0)
    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC) if ms else None


async def _links_on(c: Call) -> sharing.SharingSettings:
    if not await sharing_routes.links_on(c.db, c.settings):
        raise Failed(50, "Public links are off on this server.")
    return await sharing.get_settings(c.db)


async def _share(c: Call, link: ShareLink, chosen: sharing.SharingSettings) -> dict[str, Any]:
    try:
        url = sharing_routes.link_address(
            chosen, c.settings, sharing.open_token(c.cipher, link.token_enc)
        )
    except DecryptionError:
        url = None
    tracks = await sharing_routes.shared_tracks(c.db, link, c.conn)
    return {
        "id": str(link.id),
        "url": url,
        "description": link.title,
        "username": c.user.username,
        "created": stamp(link.created_at),
        "expires": stamp(link.expires_at),
        "lastVisited": stamp(link.last_opened_at),
        "visitCount": link.opens,
        "entry": await shapes.songs_by_keys(c.reader, [t.item_key for t in tracks]),
    }


async def _my_share(c: Call) -> ShareLink:
    value = c.need("id")
    link = await c.db.get(ShareLink, int(value)) if value.isdigit() else None
    if link is None or link.user_id != c.user.id or link.revoked_at is not None:
        raise Failed(70, "No such share")
    return link


@method("getShares")
async def shares(c: Call) -> dict[str, Any]:
    """The person's public links still working (Humpback's own: Settings → You → Links)."""
    chosen = await _links_on(c)
    now = dt.datetime.now(dt.UTC)
    links = await c.db.scalars(
        select(ShareLink)
        .where(
            ShareLink.user_id == c.user.id,
            ShareLink.connection_id == c.conn.id,
            ShareLink.revoked_at.is_(None),
            ShareLink.expires_at.is_(None) | (ShareLink.expires_at > now),
        )
        .order_by(ShareLink.created_at.desc())
    )
    return {"shares": {"share": [await _share(c, link, chosen) for link in links.all()]}}


@method("createShare")
async def create_share(c: Call) -> dict[str, Any]:
    """A public link to one album or one track (Humpback's links are of one thing; the
    description isn't kept: a link is called what it shares)."""
    chosen = await _links_on(c)
    ids = c.every("id")
    if len(ids) != 1:
        raise Failed(0, "Humpback shares one album or one track at a time.")
    kind, key = parse(ids[0], "track", "album")
    link = await sharing_routes.link_to(c.db, c.user, c.conn, kind, key, _expiry(c), c.cipher)
    await c.db.commit()
    return {"shares": {"share": [await _share(c, link, chosen)]}}


@method("updateShare")
async def update_share(c: Call) -> None:
    """When it ends (the description isn't kept)."""
    await _links_on(c)
    link = await _my_share(c)
    if c.get("expires") is not None:
        link.expires_at = _expiry(c)
    await c.db.commit()


@method("deleteShare")
async def delete_share(c: Call) -> None:
    link = await _my_share(c)
    link.revoked_at = utcnow()
    await c.db.commit()


# --- ratings, stars and plays ---------------------------------------------------------------


async def _rate(c: Call, key: int, rating: float | None) -> None:
    client = client_for(c.settings, c.http, c.conn)
    try:
        await set_rating(
            c.db, client, user_id=c.user.id, library_id=c.library_id, item_key=key, rating=rating
        )
    except NotRateable as exc:
        raise Failed(70, "Nothing here to rate with that id") from exc


def _starrable(c: Call) -> list[int]:
    return [
        *(parse(v, "track", "album", "artist")[1] for v in c.every("id")),
        *(parse(v, "album")[1] for v in c.every("albumId")),
        *(parse(v, "artist")[1] for v in c.every("artistId")),
    ]


@method("star")
async def star(c: Call) -> None:
    """A star is five stars here, or a like for someone who rates with likes."""
    star = rating_scale.of(c.user.preferences).star
    for key in _starrable(c):
        await _rate(c, key, star)


@method("unstar")
async def unstar(c: Call) -> None:
    """The star taken away: the five-star rating (or the like) cleared; any other rating
    isn't a star, and stays."""
    for key in _starrable(c):
        state = await c.db.get(UserItemState, (c.user.id, c.library_id, key))
        if (
            state is not None
            and state.user_rating is not None
            and state.user_rating >= c.reader.star
        ):
            await _rate(c, key, None)


@method("setRating")
async def rate(c: Call) -> None:
    _, key = parse(c.need("id"), "track", "album", "artist")
    stars = c.number("rating", 0, 5)
    await _rate(c, key, stars * 2.0 if stars else None)


@method("scrobble")
async def scrobble(c: Call) -> None:
    """A play, told by the app once it counts as one (`submission`, the default): into the
    history, as a play in Humpback's own player is. "Now playing" isn't kept."""
    if (c.get("submission") or "true").lower() == "false":
        return
    keys = _tracks(c.every("id"))
    times = c.every("time")
    first: dt.datetime | None = None
    heard_at = await own_plays.placed(
        c.db,
        c.settings,
        c.library_id,
        own_plays.Where(
            client=own_plays.app_name(c.get("c")),
            address=c.request.client.host if c.request.client else None,
        ),
    )
    for i, key in enumerate(keys):
        at = utcnow()
        if i < len(times) and times[i].isdigit():
            at = dt.datetime.fromtimestamp(int(times[i]) / 1000, dt.UTC)
        ref = f"subsonic:{key}:{int(at.timestamp())}"
        if await own_plays.heard(c.db, c.library_id, c.user.id, key, at, ref, heard_at):
            first = min(first, at) if first else at
    await c.db.commit()
    if first is None:
        return
    await mark_duplicates(c.db, c.user.id, first)
    await c.db.commit()
    from humpback.worker import enqueue_listen_counts, enqueue_listenbrainz

    await enqueue_listenbrainz([c.user.id])
    await enqueue_listen_counts([c.user.id])


# --- the music, the pictures and the words --------------------------------------------------


def _target(c: Call, track: Track) -> transcode.Target | None:
    """What to send a track as: the file as it is, unless the app asks for a bitrate the
    file is over (then AAC at the nearest one below)."""
    limit = c.number("maxBitRate", 0)
    if limit <= 0 or c.get("format") == "raw":
        return None
    rate = max((r for r in BITRATES if r <= limit), default=BITRATES[0])
    return transcode.capped(track, str(rate))  # type: ignore[arg-type]


@method("stream", "download")
async def stream(c: Call) -> Response:
    _, key = parse(c.need("id"), "track")
    track = await visible_track(c.db, c.user, c.conn, key)
    client = LibraryClient(
        c.settings, c.request.app.state.stream_http, c.conn.library_id, c.conn.user_id
    )
    whole = c.request.url.path.removesuffix(".view").endswith("/download")
    target = None if whole else _target(c, track)
    if not track.part_key:
        # A track a paired server shares: played straight from there, and never as a file
        # to keep.
        if whole:
            raise Failed(70, "A shared library's tracks play, but aren't downloaded.")
        return await shared_libraries.redirect(
            c.db, c.http, token_cipher(c.settings), c.user, track, target
        )
    byte_range = c.request.headers.get("range")
    if not whole:
        await live_playing.subsonic_stream(
            c.db,
            c.settings,
            c.user.id,
            c.get("c"),
            c.conn.library_id,
            item_key=track.item_key,
            duration_ms=track.duration_ms,
            target=target,
            where=Where(
                client=c.get("c"), address=c.request.client.host if c.request.client else None
            ),
        )
        await c.db.commit()
    await release(c.db)  # (converting can take a while)
    if target is not None:
        resp = await stream_converted(c.settings, client, track, target, byte_range)
    else:
        resp = await stream_file(client, track, byte_range, None)
    resp.body_iterator = live_playing.metered(resp.body_iterator, c.user.id)
    return resp


@method("getCoverArt")
async def cover_art(c: Call) -> Response:
    kind, key = parse(c.need("id"))
    path: str | None = None
    if kind == "playlist":
        row = await _my_playlist(c, key)
        path = f"/playlists/{row.id}/composite" if row.pictured_at else None
    elif kind == "artist":
        path = await c.db.scalar(
            select(Artist.thumb).where(Artist.library_id == c.library_id, Artist.item_key == key)
        )
    else:
        if kind == "track":
            track = await c.db.get(Track, (c.library_id, key))
            path = track.thumb if track else None
            key = (track.album_item_key if track else None) or 0
        path = (
            await c.db.scalar(
                select(Album.thumb).where(Album.library_id == c.library_id, Album.item_key == key)
            )
            or path
        )
    if not path:
        raise Failed(70, "No picture for that")
    client = client_for(c.settings, c.http, c.conn)
    size = c.number("size", FULL, 4000) or FULL
    await release(c.db)
    data, media_type = await client.photo(path, size)
    return Response(
        data, media_type=media_type, headers={"Cache-Control": "private, max-age=86400"}
    )


async def _words(c: Call, track: Track) -> tuple[bool, list[dict[str, Any]]]:
    found = await track_lyrics(c.db, c.library_id, track.item_key)
    kind, lines = found.kind, found.lines
    synced = kind in ("word", "synced")
    return synced, [
        {"start": line.time_ms, "value": line.text} if synced else {"value": line.text}
        for line in lines
    ]


@method("getLyricsBySongId")
async def lyrics_by_id(c: Call) -> dict[str, Any]:
    _, key = parse(c.need("id"), "track")
    track = await visible_track(c.db, c.user, c.conn, key)
    synced, lines = await _words(c, track)
    if not lines:
        return {"lyricsList": {"structuredLyrics": []}}
    song = await _song(c, key)
    return {
        "lyricsList": {
            "structuredLyrics": [
                {
                    "displayArtist": song["artist"],
                    "displayTitle": song["title"],
                    "lang": "und",
                    "synced": synced,
                    "line": lines,
                }
            ]
        }
    }


@method("getLyrics")
async def lyrics_by_name(c: Call) -> dict[str, Any]:
    """The older way: by the artist's and the track's names."""
    artist, title = c.get("artist") or "", c.get("title") or ""
    query, _ = shapes.song_select(c.reader)
    row = (
        await c.db.execute(
            query.where(
                func.lower(Track.title) == title.lower(),
                func.lower(func.coalesce(Track.original_title, Artist.title)) == artist.lower(),
            ).limit(1)
        )
    ).first()
    if row is None:
        return {"lyrics": {}}
    _, lines = await _words(c, row[0])
    return {
        "lyrics": {
            "artist": artist,
            "title": title,
            "value": "\n".join(line["value"] for line in lines),
        }
    }
