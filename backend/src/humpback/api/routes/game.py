"""Guess the intro: a game in the Rate cards. A song plays with the card hidden; the player
guesses the song, album or artist from the library. The iPhone app takes rounds along to play
offline (`…/packs`), with the library's names to guess from (`…/names`)."""

from __future__ import annotations

import datetime as dt
import random
import re
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.auth import load_preferences
from humpback.api.routes.libraries import (
    connection_client,
    get_connection,
    playing_client,
    writing_client,
)
from humpback.api.routes.previews import preview_out, visible_track
from humpback.api.schemas import (
    GameAnswerOut,
    GameCheckIn,
    GameCheckOut,
    GameMode,
    GameNameOut,
    GameNamesOut,
    GamePackIn,
    GamePackRoundOut,
    GamePlaylistIn,
    GamePlaylistOut,
    GameResultIn,
    GameRoundOut,
    GameSearchItem,
    GameStatsOut,
    LeaderboardRow,
)
from humpback.db.models import (
    Album,
    Artist,
    GameRound,
    GameStats,
    Library,
    LibraryConnection,
    Track,
    User,
)
from humpback.errors import LibraryError
from humpback.library.queries import like_pattern, visible
from humpback.previews import PreviewError, get_clip
from humpback.sync.parse import fold, normalise_artist, normalise_title

router = APIRouter(prefix="/api/libraries/{library_id}/game", tags=["game"])
stats_router = APIRouter(prefix="/api/game", tags=["game"])
sample_router = APIRouter(prefix="/api/libraries/{library_id}/rate", tags=["ratings"])

# Titles shorter than this (letters and digits) are too easy to stumble on: not played.
MIN_TITLE = 4
# Rating (Play songs): one of an album's or artist's most popular songs.
TOP_SONGS = 3
# The game's album / artist rounds with well-known songs: any of their top five (the top
# three made the biggest hit come up too often).
KNOWN_SONGS = 5
# Songs tried for a round before giving up (each may need a clip made).
MAX_TRIES = 3
VARIOUS = ("various artists", "various", "va")
# Artist and album guesses shorter than this match the start of names only.
SHORT_QUERY = 3


# Album / artist rounds by game setting: how deep into their songs to go.
POPULARITY_POOLS = {"popular": (0, KNOWN_SONGS), "mixed": (0, 10), "deep": (10, 60)}


def by_popularity(songs: list[Track], popularity: str) -> list[Track]:
    """The songs to choose from: the top 5, the top 10, or the rest (deep cuts; the
    least popular half when there are 10 or fewer)."""
    start, end = POPULARITY_POOLS.get(popularity, POPULARITY_POOLS["popular"])
    if popularity == "deep" and len(songs) <= start:
        # The less popular half (the middle song of an odd number counts as popular).
        return songs[(len(songs) + 1) // 2 :] or songs
    return songs[start:end] or songs[:KNOWN_SONGS]


def title_ok(title: str) -> bool:
    return sum(c.isalnum() for c in fold(title)) >= MIN_TITLE


async def _top_tracks(
    db: DbDep,
    user_id: int,
    conn: LibraryConnection,
    column: Any,
    key: int,
    limit: int,
    *,
    short_titles: bool = False,
) -> list[Track]:
    """An album's or artist's songs, most popular first (one release per song)."""
    state, cond, where = visible(Track, user_id, conn)
    rows = list(
        await db.scalars(
            select(Track)
            .join(state, cond)
            .where(*where, column == key, Track.part_key.is_not(None))
            .order_by(Track.popularity.desc().nulls_last(), Track.item_key)
            .limit(limit * 3)
        )
    )
    seen: set[str] = set()
    out = []
    for track in rows:
        if track.title_norm in seen or not (short_titles or title_ok(track.title)):
            continue
        seen.add(track.title_norm)
        out.append(track)
    return out[:limit]


async def pick_song(
    db: DbDep,
    user: Any,
    conn: LibraryConnection,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    mode: GameMode,
    item_key: int,
    *,
    for_game: bool,
    popularity: str = "popular",
) -> GameRoundOut:
    """The song to play for a card: the song itself, or one of an album's or artist's most
    popular songs, avoiding silent intros. For the game, songs with very short titles or a
    silent intro aren't played at all; for rating, the silence is skipped instead."""
    if mode == "track":
        track = await visible_track(db, user, conn, item_key)
        if for_game and not title_ok(track.title):
            return GameRoundOut(playable=False, reason="short-title", preview=None)
        candidates = [track]
    else:
        column = Track.album_item_key if mode == "album" else Track.artist_item_key
        songs = await _top_tracks(
            db, user.id, conn, column, item_key, 60, short_titles=not for_game
        )
        candidates = by_popularity(songs, popularity) if for_game else songs[:TOP_SONGS]
        random.shuffle(candidates)
    if not candidates:
        return GameRoundOut(playable=False, reason="no-file", preview=None)
    client = playing_client(conn, cipher, settings, http)
    reason = "no-file"
    fallback: GameRoundOut | None = None
    for track in candidates[:MAX_TRIES]:
        try:
            clip = await get_clip(db, settings, client, track)
        except PreviewError:
            continue
        found = GameRoundOut(
            playable=True,
            reason=None,
            preview=preview_out(conn.library_id, track.item_key, clip),
            song_title=track.title,
        )
        if not clip.quiet_intro:
            return found
        reason = "quiet-intro"
        fallback = fallback or found
    if fallback is not None and not for_game:
        return fallback  # every candidate starts quietly: play one, from where it starts
    return GameRoundOut(playable=False, reason=reason, preview=None)


@router.get(
    "/round",
    response_model=GameRoundOut,
    dependencies=[rate_limit("game-round", limit=60, window=60)],
)
async def game_round(
    library_id: int,
    mode: GameMode,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> GameRoundOut:
    """The song to play for a game round (not played: very short titles, silent intros)."""
    conn = await get_connection(db, user, library_id)
    popularity = load_preferences(user).game.popularity
    return await pick_song(
        db, user, conn, settings, http, cipher, mode, item_key, for_game=True, popularity=popularity
    )


@sample_router.get(
    "/sample",
    response_model=GameRoundOut,
    dependencies=[rate_limit("rate-sample", limit=90, window=60)],
)
async def rate_sample(
    library_id: int,
    mode: GameMode,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> GameRoundOut:
    """A song to listen to while rating a card: the song itself (from where the music
    starts), or one of an album's or artist's most popular songs without a silent intro."""
    conn = await get_connection(db, user, library_id)
    return await pick_song(db, user, conn, settings, http, cipher, mode, item_key, for_game=False)


@router.get("/search", response_model=list[GameSearchItem])
async def game_search(
    library_id: int,
    db: DbDep,
    user: UserDep,
    kind: GameMode,
    q: Annotated[str, Query(max_length=100)] = "",
    artist: Annotated[int | None, Query(description="Songs by this artist only.")] = None,
) -> list[GameSearchItem]:
    """Guess suggestions from the library: artists, albums or songs whose name contains
    `q` (artists and albums: starts with it, for one or two letters: "U2"). With `artist`,
    that artist's songs (their most popular ones when `q` is empty)."""
    conn = await get_connection(db, user, library_id)
    q = q.strip()
    if kind != "track" and len(q) < 1:
        return []
    like = (
        like_pattern(q) if len(q) >= SHORT_QUERY else like_pattern(q)[1:]
    )  # "u2%": names starting so
    if kind == "artist":
        state, cond, where = visible(Artist, user.id, conn, mine=True)
        rows = await db.scalars(
            select(Artist)
            .join(state, cond)
            .where(
                *where,
                Artist.title.ilike(like, escape="\\"),
                func.lower(func.btrim(Artist.title)).not_in(VARIOUS),
            )
            .order_by(
                (func.lower(Artist.title) == q.lower()).desc(),
                Artist.popularity.desc().nulls_last(),
                Artist.title,
            )
            .limit(8)
        )
        return [
            GameSearchItem(
                item_key=a.item_key, kind="artist", title=a.title, subtitle=None, thumb=a.thumb
            )
            for a in rows
        ]
    if kind == "album":
        state, cond, where = visible(Album, user.id, conn, mine=True)
        owner = aliased(Artist)
        album_rows = await db.execute(
            select(Album, owner.title)
            .join(state, cond)
            .outerjoin(
                owner,
                (owner.library_id == Album.library_id) & (owner.item_key == Album.artist_item_key),
            )
            .where(*where, Album.title.ilike(like, escape="\\"))
            .order_by(
                (func.lower(Album.title) == q.lower()).desc(),
                Album.popularity.desc().nulls_last(),
                Album.title,
            )
            .limit(8)
        )
        return [
            GameSearchItem(
                item_key=a.item_key, kind="album", title=a.title, subtitle=name, thumb=a.thumb
            )
            for a, name in album_rows.all()
        ]
    if not q and artist is None:
        return []
    state, cond, where = visible(Track, user.id, conn, mine=True)
    owner = aliased(Artist)
    filters = [*where]
    if q:
        filters.append(Track.title.ilike(like_pattern(q), escape="\\"))
    if artist is not None:
        filters.append(Track.artist_item_key == artist)
    track_rows = await db.execute(
        select(Track, func.coalesce(Track.original_title, owner.title), Album.thumb)
        .join(state, cond)
        .outerjoin(
            owner,
            (owner.library_id == Track.library_id) & (owner.item_key == Track.artist_item_key),
        )
        .outerjoin(
            Album,
            (Album.library_id == Track.library_id) & (Album.item_key == Track.album_item_key),
        )
        .where(*filters)
        .order_by(Track.popularity.desc().nulls_last(), Track.item_key)
        .limit(60)
    )
    # (A song once, however many releases: by the track's own artist, as a compilation's album
    # artist is Various Artists.)
    seen: set[tuple[str | int | None, str]] = set()
    out = []
    for track, artist_name, thumb in track_rows.all():
        key = (track.artist_key or track.artist_item_key, track.title_norm)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            GameSearchItem(
                item_key=track.item_key,
                kind="track",
                title=track.title,
                subtitle=artist_name,
                thumb=thumb,
            )
        )
        if len(out) == (15 if artist is not None else 10):
            break
    return out


async def _artist_of(db: DbDep, library_id: int, item: Track | Album | Artist) -> Artist | None:
    if isinstance(item, Artist):
        return item
    if item.artist_item_key is None:
        return None
    return await db.get(Artist, (library_id, item.artist_item_key))


# The game is forgiving about versions: "Song", "Song (Remastered)", "Song - Single Version"
# and "Song [Live]" are the same answer, as are an album and its deluxe edition.
_VERSION = re.compile(r"\s*(?:[\(\[][^\)\]]*[\)\]]|\s[-\u2013\u2014]\s.*)$")
_FEATURING = re.compile(r"\s+(?:feat\.?|ft\.?|featuring|with)\s.*$", re.IGNORECASE)


def core_title(title: str) -> str:
    previous = None
    text = title.strip()
    while previous != text and text:
        previous = text
        stripped = _VERSION.sub("", text)
        text = stripped if stripped.strip() else text  # "(What's the Story)" stays
    return normalise_title(text)


def core_artist(name: str | None) -> str | None:
    if not name:
        return None
    return normalise_artist(_FEATURING.sub("", name.strip()))


async def performer(db: DbDep, library_id: int, item: Track | Album | Artist) -> str | None:
    """Who it's by, as a name: a compilation's song is by its performer (the track artist),
    not "Various Artists"."""
    if isinstance(item, Track) and item.original_title:
        return core_artist(item.original_title)
    artist = await _artist_of(db, library_id, item)
    return core_artist(artist.title) if artist else None


MODELS: dict[str, Any] = {  # song, album or artist model by game mode
    "track": Track,
    "album": Album,
    "artist": Artist,
}


@router.post(
    "/packs",
    response_model=list[GamePackRoundOut],
    dependencies=[rate_limit("game-pack", limit=30, window=60)],
)
async def game_pack(
    library_id: int,
    body: GamePackIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> list[GamePackRoundOut]:
    """Rounds to play offline (the iPhone app), one for each card, as `…/round` makes them, each
    with its answer, for the phone to check guesses itself (with `…/names`). A card that's gone,
    or can't be played, comes back not playable."""
    conn = await get_connection(db, user, library_id)
    popularity = load_preferences(user).game.popularity
    out = []
    for key in body.item_keys:
        target = await db.get(MODELS[body.mode], (conn.library_id, key))
        try:
            found = await pick_song(
                db,
                user,
                conn,
                settings,
                http,
                cipher,
                body.mode,
                key,
                for_game=True,
                popularity=popularity,
            )
        except HTTPException, LibraryError:
            found = GameRoundOut(playable=False, reason="no-file", preview=None)
        playable = target is not None and found.playable
        answer = (
            GameAnswerOut(
                core=None if isinstance(target, Artist) else core_title(target.title),
                by=await performer(db, conn.library_id, target),
            )
            if playable and target is not None
            else None
        )
        out.append(
            GamePackRoundOut(
                **found.model_dump(exclude={"playable"}),
                playable=playable,
                item_key=key,
                answer=answer,
            )
        )
    return out


@router.get(
    "/names",
    response_model=GameNamesOut,
    dependencies=[rate_limit("game-names", limit=6, window=60)],
)
async def game_names(library_id: int, db: DbDep, user: UserDep) -> GameNamesOut:
    """Every artist, album and track a guess can be, the best known first, with what guesses
    are compared by: for the iPhone app to guess offline as `…/search` and `…/check` would."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    artist_rows = list(
        await db.scalars(
            select(Artist)
            .join(state, cond)
            .where(*where, func.lower(func.btrim(Artist.title)).not_in(VARIOUS))
            .order_by(Artist.popularity.desc().nulls_last(), Artist.title, Artist.item_key)
        )
    )
    by_key = {a.item_key: core_artist(a.title) for a in artist_rows}
    names = {a.item_key: a.title for a in artist_rows}
    artists = [
        GameNameOut(
            item_key=a.item_key,
            title=a.title,
            subtitle=None,
            artist=None,
            core=None,
            by=by_key[a.item_key],
        )
        for a in artist_rows
    ]
    owner = aliased(Artist)
    state, cond, where = visible(Album, user.id, conn, mine=True)
    album_rows = await db.execute(
        select(Album, owner.title)
        .join(state, cond)
        .outerjoin(
            owner,
            (owner.library_id == Album.library_id) & (owner.item_key == Album.artist_item_key),
        )
        .where(*where)
        .order_by(Album.popularity.desc().nulls_last(), Album.title, Album.item_key)
    )
    albums = [
        GameNameOut(
            item_key=a.item_key,
            title=a.title,
            subtitle=name,
            artist=a.artist_item_key,
            core=core_title(a.title),
            by=core_artist(name),
        )
        for a, name in album_rows.all()
    ]
    state, cond, where = visible(Track, user.id, conn, mine=True)
    track_rows = await db.execute(
        select(Track)
        .join(state, cond)
        .where(*where)
        .order_by(Track.popularity.desc().nulls_last(), Track.item_key)
    )
    # (A song once, however many releases: as `…/search` has them.)
    seen: set[tuple[str | int | None, str]] = set()
    tracks = []
    for (track,) in track_rows.all():
        key = (track.artist_key or track.artist_item_key, track.title_norm)
        if key in seen:
            continue
        seen.add(key)
        shown = track.original_title or names.get(track.artist_item_key or -1)
        by = (
            core_artist(track.original_title)
            if track.original_title
            else by_key.get(track.artist_item_key or -1)
        )
        tracks.append(
            GameNameOut(
                item_key=track.item_key,
                title=track.title,
                subtitle=shown,
                artist=track.artist_item_key,
                core=core_title(track.title),
                by=by,
            )
        )
    return GameNamesOut(artists=artists, albums=albums, tracks=tracks)


@router.post("/check", response_model=GameCheckOut)
async def game_check(library_id: int, body: GameCheckIn, db: DbDep, user: UserDep) -> GameCheckOut:
    """Whether a guess is right: the same song on any release, the same album (or a release
    of it with the same title), or the same artist. In song and album modes, also whether
    the guess (or the artist picked) is by the right artist."""
    conn = await get_connection(db, user, library_id)
    guess_kind = body.guess_kind or body.mode
    target = await db.get(MODELS[body.mode], (conn.library_id, body.target))
    guess = await db.get(MODELS[guess_kind], (conn.library_id, body.guess))
    if target is None or guess is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    target_by = await performer(db, conn.library_id, target)
    guess_by = await performer(db, conn.library_id, guess)
    same_artist = target.item_key == guess.item_key or (
        target_by is not None and target_by == guess_by
    )
    if isinstance(target, Artist) and isinstance(guess, Artist):
        return GameCheckOut(correct=same_artist, artist_correct=None)
    if isinstance(target, Track) and isinstance(guess, Track):
        # Any version of the song: the album's, a compilation's, a remaster, a single edit.
        correct = target.item_key == guess.item_key or (
            same_artist and core_title(target.title) == core_title(guess.title)
        )
    elif isinstance(target, Album) and isinstance(guess, Album):
        correct = target.item_key == guess.item_key or (
            same_artist and core_title(target.title) == core_title(guess.title)
        )
    else:
        correct = False  # an artist picked while guessing a song or album
    return GameCheckOut(correct=correct, artist_correct=same_artist or correct)


PLAYLIST_SONGS = 5


@router.get("/playlists", response_model=list[str])
async def game_playlists(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> list[str]:
    """Names of your ordinary playlists (for the game's settings)."""
    conn = await get_connection(db, user, library_id)
    try:
        found = await connection_client(conn, cipher, settings, http).audio_playlists()
    except (LibraryError, httpx.HTTPError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The playlists couldn't be read.") from exc
    return sorted({str(p.get("title")) for p in found if p.get("title") and not p.get("smart")})


@router.post("/playlist", response_model=GamePlaylistOut)
async def add_to_game_playlist(
    library_id: int,
    body: GamePlaylistIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> GamePlaylistOut:
    """Add the card's artist's five most popular songs to your game playlist in Plex (made
    when it doesn't exist yet). Songs already in it are left out."""
    conn = await get_connection(db, user, library_id)
    target = await db.get(MODELS[body.mode], (conn.library_id, body.target))
    artist = await _artist_of(db, conn.library_id, target) if target is not None else None
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    songs = await _top_tracks(
        db,
        user.id,
        conn,
        Track.artist_item_key,
        artist.item_key,
        PLAYLIST_SONGS,
        short_titles=True,
    )
    songs = songs[:PLAYLIST_SONGS]
    if not songs:
        raise HTTPException(status.HTTP_409_CONFLICT, f"No tracks by {artist.title} to add.")
    name = load_preferences(user).game.playlist.strip()
    server = await db.get(Library, conn.library_id)
    assert server is not None
    client = writing_client(conn, cipher, settings, http)
    try:
        existing = next(
            (
                p
                for p in await client.audio_playlists()
                if not p.get("smart") and str(p.get("title", "")).casefold() == name.casefold()
            ),
            None,
        )
        if existing is None:
            await client.create_playlist(
                name, server.machine_identifier, [s.item_key for s in songs]
            )
            return GamePlaylistOut(playlist=name, added=[s.title for s in songs], already=0)
        key = int(existing["ratingKey"])
        have = set(await client.playlist_item_keys(key))
        new = [s for s in songs if s.item_key not in have]
        if new:
            await client.add_to_playlist(key, server.machine_identifier, [s.item_key for s in new])
        return GamePlaylistOut(
            playlist=str(existing.get("title") or name),
            added=[s.title for s in new],
            already=len(songs) - len(new),
        )
    except (LibraryError, httpx.HTTPError) as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Plex couldn't update the playlist."
        ) from exc


# A round played offline is counted when it was played, at most this far back.
PLAYED_BACK = dt.timedelta(days=30)


def _stats_out(row: GameStats) -> GameStatsOut:
    return GameStatsOut(
        mode=row.mode,
        rounds=row.rounds,
        correct=row.correct,
        points=row.points,
        best_streak=row.best_streak,
    )


@stats_router.get("/stats", response_model=list[GameStatsOut])
async def game_stats(db: DbDep, user: UserDep) -> list[GameStatsOut]:
    rows = await db.scalars(select(GameStats).where(GameStats.user_id == user.id))
    return [_stats_out(r) for r in rows]


@stats_router.post("/results", response_model=GameStatsOut)
async def game_result(body: GameResultIn, db: DbDep, user: UserDep) -> GameStatsOut:
    """Record a finished round: totals and the best streak per mode. One played offline says
    when (`played_at`), so it falls in the right game on the scores page."""
    now = dt.datetime.now(dt.UTC)
    played_at = (
        min(max(body.played_at, now - PLAYED_BACK), now) if body.played_at is not None else None
    )
    stmt = insert(GameStats).values(
        user_id=user.id,
        mode=body.mode,
        rounds=1,
        correct=int(body.correct),
        points=body.points,
        best_streak=body.streak,
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[GameStats.user_id, GameStats.mode],
            set_={
                "rounds": GameStats.rounds + 1,
                "correct": GameStats.correct + int(body.correct),
                "points": GameStats.points + body.points,
                "best_streak": func.greatest(GameStats.best_streak, body.streak),
                "updated_at": func.now(),
            },
        )
    )
    db.add(
        GameRound(
            user_id=user.id,
            mode=body.mode,
            correct=body.correct,
            points=body.points,
            streak=body.streak,
            **({"created_at": played_at} if played_at is not None else {}),
        )
    )
    await db.commit()
    row = await db.get(GameStats, (user.id, body.mode), populate_existing=True)
    assert row is not None
    return _stats_out(row)


# Rounds without a break this long are one game (for "latest game").
GAME_BREAK = "30 minutes"

_LATEST_GAMES = text(
    f"""
    WITH r AS (
        SELECT user_id, created_at, points,
               CASE WHEN lag(created_at) OVER w IS NULL
                         OR created_at - lag(created_at) OVER w > interval '{GAME_BREAK}'
                    THEN 1 ELSE 0 END AS new_game
        FROM game_rounds
        WHERE CAST(:mode AS text) IS NULL OR mode = :mode
        WINDOW w AS (PARTITION BY user_id ORDER BY created_at, id)
    ),
    g AS (
        SELECT user_id, created_at, points,
               sum(new_game) OVER (PARTITION BY user_id ORDER BY created_at
                                   ROWS UNBOUNDED PRECEDING) AS game
        FROM r
    )
    SELECT user_id, sum(points) AS score, count(*) AS rounds, max(created_at) AS played_at
    FROM g
    WHERE (user_id, game) IN (SELECT user_id, max(game) FROM g GROUP BY user_id)
    GROUP BY user_id
    """  # noqa: S608 - a constant
)


@stats_router.get("/leaderboard", response_model=list[LeaderboardRow])
async def leaderboard(
    db: DbDep, user: UserDep, mode: GameMode | None = None
) -> list[LeaderboardRow]:
    """Everyone's Guess the intro scores on this instance (all modes, or one), the most
    points first: totals, best streak and their latest game."""
    filters = [GameStats.mode == mode] if mode else []
    totals = await db.execute(
        select(
            User.id,
            User.username,
            User.thumb_url,
            func.sum(GameStats.points),
            func.sum(GameStats.rounds),
            func.sum(GameStats.correct),
            func.max(GameStats.best_streak),
        )
        .join(GameStats, GameStats.user_id == User.id)
        .where(*filters)
        .group_by(User.id)
    )
    latest = {row.user_id: row for row in (await db.execute(_LATEST_GAMES, {"mode": mode})).all()}
    rows = []
    for user_id, name, thumb, points, rounds, correct, streak in totals.all():
        last = latest.get(user_id)
        rows.append(
            LeaderboardRow(
                user_id=user_id,
                username=name,
                thumb_url=thumb,
                you=user_id == user.id,
                points=int(points or 0),
                rounds=int(rounds or 0),
                correct=int(correct or 0),
                best_streak=int(streak or 0),
                last_score=int(last.score) if last else None,
                last_rounds=int(last.rounds) if last else None,
                last_played_at=last.played_at if last else None,
            )
        )
    rows.sort(key=lambda r: (-r.points, -r.best_streak, r.username.lower()))
    return rows
