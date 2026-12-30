"""The quiz (Play → Games): the kinds of question there's enough for, a game of ten
questions, its answers one at a time, and everyone's scores. The questions are made by
`humpback.quiz` from what's loaded here; the answers stay on the server."""

from __future__ import annotations

import datetime as dt
import random
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import ColumnElement, Integer, and_, cast, delete, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import cover_words, previews, quiz
from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection, playing_client
from humpback.api.routes.previews import visible_track
from humpback.api.schemas import (
    Preferences,
    QuizAnswerIn,
    QuizAnswerOut,
    QuizIn,
    QuizKindOut,
    QuizLeaderboardRow,
    QuizLevel,
    QuizOut,
    QuizPackGameOut,
    QuizPackIn,
    QuizPackOut,
    QuizPackQuestionOut,
    QuizPackRules,
    QuizPlayedIn,
    QuizPlayedOut,
    QuizQuestionOut,
)
from humpback.artist_countries import ArtistKey, countries_for
from humpback.cover_colours import PLAIN
from humpback.db.models import (
    Album,
    AlbumColour,
    Artist,
    ArtistDay,
    ArtistYears,
    BandMembers,
    CoverWords,
    LibraryConnection,
    Listen,
    MediaFile,
    NumberOne,
    QuizGame,
    Track,
    TrackLyrics,
    User,
)
from humpback.library.queries import visible
from humpback.player.lyrics import parse as parse_lyrics
from humpback.playlists.imports import split_artists
from humpback.sync.parse import normalise_artist

router = APIRouter(prefix="/api/libraries/{library_id}/quiz", tags=["quiz"])
games_router = APIRouter(prefix="/api/quiz", tags=["quiz"])

VARIOUS = {"various artists", "various", "va"}
# Lyrics read for a game: the level's tracks to ask about, and others for wrong choices (the same
# artists', so many by each; and anyone's).
LYRIC_SUBJECTS = 40
LYRIC_SAME = 6
LYRIC_OTHERS = 120
# An album whose tracks are asked about has at least this many.
TRACKS_LEAST = 5
# Covers read, the most popular ones.
ORIGINALS_MOST = 2000
# The player's scrobbles: how long each list is, how many questions it can give, the fewest
# scrobbles that count, the fewest for asking when an artist was first scrobbled, and the
# earliest day believed (Last.fm began in 2002: anything before is a clock that was wrong).
HISTORY_LIST = 60
HISTORY_EACH = 12
SCROBBLES_LEAST = 5
FIRST_LEAST = 20
HISTORY_FROM = dt.datetime(2002, 1, 1, tzinfo=dt.UTC)
# A track whose intro is played backwards is at least this long.
SOUND_LEAST_MS = 90_000
# What of a kept question its player sees.
PUBLIC = ("kind", "prompt", "quote", "picture", "whole", "choices", "mask")
# A game not finished in this long is let go (it never counts).
UNFINISHED = dt.timedelta(days=1)
# Offline packs (the iPhone app): a game is kept unplayed this long, and a player keeps at most
# this many (making more lets the oldest go).
PACK_KEPT = dt.timedelta(days=30)
PACK_MOST = 30
# A number one this long (or longer) is more likely a gap in Wikipedia's list: not asked about.
LONGEST_RUN = dt.timedelta(days=365)
# Taking turns: each player's questions, unless asked otherwise.
EACH = 5


async def _scrobbles(db: AsyncSession, user_id: int, *columns: Any) -> dict[Any, int]:
    """The player's scrobbles, counted by the listens' columns given (one: by that value;
    more: by a tuple of them)."""
    rows = await db.execute(
        select(*columns, func.count())
        .where(Listen.user_id == user_id, Listen.duplicate_of.is_(None))
        .group_by(*columns)
    )
    if len(columns) == 1:
        return {row[0]: int(row[1]) for row in rows.all()}
    return {tuple(row[:-1]): int(row[-1]) for row in rows.all()}


def _lyrics_text(row: Any) -> str:
    """A track's lyrics as plain lines: its own files' first, else what LRCLIB had."""
    for text in (row.existing_txt, row.existing_lrc, row.existing_embedded, row.plain, row.synced):
        if text:
            kind, lines = parse_lyrics(text)
            if kind != "none":
                return "\n".join(line.text for line in lines)
    return ""


async def load(
    db: AsyncSession,
    user: User,
    conn: LibraryConnection,
    level: QuizLevel | None,
    rng: random.Random,
    newer: Collection[str] = (),
) -> quiz.QuizData:
    """What the quiz can ask about in this library. `level`: read the lyrics for a game at
    that level (adaptive: every level's; None: only count them). `newer`: which of the newer
    kinds (quiz.NEWER) the player's app can show."""
    library_id = conn.library_id
    data = quiz.QuizData(kinds=tuple(k for k in quiz.KINDS if k not in quiz.NEWER or k in newer))

    # Artists, how familiar each is, and their facts.
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    artists = [
        a
        for a in (
            await db.execute(
                select(
                    Artist.item_key,
                    Artist.title,
                    Artist.thumb,
                    Artist.mbid,
                    Artist.name_key,
                    Artist.score,
                )
                .join(state, cond)
                .where(*where)
            )
        ).all()
        if a.title.strip().casefold() not in VARIOUS
    ]
    by_artist = await _scrobbles(db, user.id, Listen.artist_key)
    countries, _ = await countries_for(
        db, library_id, [ArtistKey(a.item_key, a.title, a.mbid, a.name_key) for a in artists]
    )
    mbids = sorted({a.mbid for a in artists if a.mbid})
    members: dict[str, tuple[tuple[str, str, str | None], ...]] = {}
    played_by: dict[str, dict[str, tuple[str, ...]]] = {}
    started: dict[str, int] = {}
    group: dict[str, bool] = {}
    now: dict[str, tuple[str, ...]] = {}
    days: dict[tuple[str, str], dt.date] = {}
    for start in range(0, len(mbids), 5000):
        chunk = mbids[start : start + 5000]
        for band in await db.scalars(select(BandMembers).where(BandMembers.mbid.in_(chunk))):
            # Not a group, and no error: one person (with an error, it isn't known).
            if band.is_group or band.error is None:
                group[band.mbid] = band.is_group
            if not band.is_group:
                continue
            listed = tuple(
                (
                    str(m["mbid"]),
                    str(m["name"]),
                    f"/api/band-member-photos/{m['mbid']}" if m.get("photo") else None,
                )
                for m in band.members
                if m.get("mbid") and m.get("name")
            )
            if listed:
                members[band.mbid] = listed
                played_by[band.mbid] = {
                    str(m["mbid"]): tuple(str(i) for i in m["instruments"])
                    for m in band.members
                    if m.get("mbid") and m.get("instruments")
                }
                now[band.mbid] = tuple(
                    str(m["name"]) for m in band.members if m.get("current") and m.get("name")
                )
        for years in await db.scalars(select(ArtistYears).where(ArtistYears.mbid.in_(chunk))):
            if years.periods and years.periods[0] and years.periods[0][0]:
                started[years.mbid] = int(years.periods[0][0])
        if "life" in newer:
            for day in await db.scalars(
                select(ArtistDay).where(
                    ArtistDay.mbid.in_(chunk), ArtistDay.kind.in_(("born", "died"))
                )
            ):
                days[day.mbid, day.kind] = day.day
    for a in artists:
        data.artists[a.item_key] = quiz.ArtistFacts(
            key=a.item_key,
            title=a.title,
            thumb=a.thumb,
            familiar=quiz.Familiar(by_artist.get(a.name_key, 0), a.score or 0),
            country=countries.get(a.item_key),
            started=started.get(a.mbid) if a.mbid else None,
            members=members.get(a.mbid, ()) if a.mbid else (),
            group=group.get(a.mbid) if a.mbid else None,
            now=now.get(a.mbid, ()) if a.mbid else (),
            plays=played_by.get(a.mbid, {}) if a.mbid else {},
            born=days.get((a.mbid, "born")) if a.mbid else None,
            died=days.get((a.mbid, "died")) if a.mbid else None,
        )
    name_keys = {a.item_key: a.name_key for a in artists}

    # Studio albums: with a year (an album whose title the artist has with another year too, a
    # reissue say, isn't asked about), and with a cover.
    state, cond, where = visible(Album, user.id, conn, mine=True)
    albums = (
        await db.execute(
            select(
                Album.item_key,
                Album.title,
                Album.title_norm,
                Album.thumb,
                Album.artist_item_key,
                Album.year,
                Album.score,
                AlbumColour.plain,
                CoverWords.picture.label("words_on"),
                CoverWords.hidden,
                CoverWords.plain.label("plain_left"),
            )
            .join(state, cond)
            .outerjoin(
                AlbumColour,
                (AlbumColour.library_id == Album.library_id)
                & (AlbumColour.item_key == Album.item_key)
                & (AlbumColour.thumb == Album.thumb),
            )
            .outerjoin(
                CoverWords,
                (Album.thumb == literal(cover_words.OWN) + CoverWords.picture)
                & (func.jsonb_array_length(CoverWords.boxes) > 0),
            )
            .where(
                *where,
                Album.release_type == "Album",
                Album.year.is_not(None) | Album.thumb.is_not(None),
            )
        )
    ).all()
    years_of: dict[tuple[int | None, str | None], set[int]] = defaultdict(set)
    for al in albums:
        if al.year is not None:
            years_of[al.artist_item_key, al.title_norm].add(al.year)
    by_album = await _scrobbles(db, user.id, Listen.artist_key, Listen.album_key)
    for al in albums:
        if al.artist_item_key not in data.artists:
            continue
        plays = by_album.get((name_keys.get(al.artist_item_key), al.title_norm), 0)
        facts = quiz.AlbumFacts(
            key=al.item_key,
            title=al.title,
            thumb=al.thumb,
            artist=al.artist_item_key,
            year=al.year,
            familiar=quiz.Familiar(plays, al.score or 0),
            covered=cover_words.covered_path(al.words_on) if al.words_on else None,
        )
        if al.year is not None and len(years_of[al.artist_item_key, al.title_norm]) == 1:
            data.albums.append(facts)
        # (A cover that's all but one colour is nothing to go by, nor one with its words hidden
        # when that leaves too little of it. Not looked at yet: it counts, as it is.)
        if al.thumb:
            bare = max(al.plain or 0, al.plain_left or 0) >= PLAIN
            bare = bare or (al.hidden or 0) > cover_words.MOST_HIDDEN
            (data.plain if bare else data.covers).append(facts)

    await _number_ones(db, user, data, by_artist)

    by_track = await _scrobbles(db, user.id, Listen.artist_key, Listen.track_key)
    if "backwards" in newer or "longest" in newer:
        await _sounds(db, user, conn, data, by_track)
    if "tracklist" in newer:
        await _tracklists(db, library_id, data)
    if "originals" in newer:
        await _originals(db, user, conn, data, by_track)
    if "history" in newer:
        await _history(db, user, data, name_keys)

    # Tracks with lyrics: all of them counted, some of them read.
    state, cond, where = visible(Track, user.id, conn, mine=True)
    has_text = func.coalesce(
        TrackLyrics.existing_txt,
        TrackLyrics.existing_lrc,
        TrackLyrics.existing_embedded,
        TrackLyrics.plain,
        TrackLyrics.synced,
    ).is_not(None)
    lyric_tracks = (
        await db.execute(
            select(
                Track.item_key,
                Track.title,
                Track.artist_item_key,
                Track.artist_key,
                Track.title_norm,
                Track.score,
                TrackLyrics.media_file_id,
            )
            .join(state, cond)
            .join(
                MediaFile,
                (MediaFile.library_id == Track.library_id) & (MediaFile.item_key == Track.item_key),
            )
            .join(TrackLyrics, TrackLyrics.media_file_id == MediaFile.id)
            .where(*where, has_text, TrackLyrics.status != "instrumental")
        )
    ).all()
    lyric_tracks = [t for t in lyric_tracks if t.artist_item_key in data.artists]
    data.lyrics_count = len(lyric_tracks)
    if level is None or data.lyrics_count < quiz.NEEDS["lyrics"]:
        return data

    def familiar(t: Any) -> quiz.Familiar:
        return quiz.Familiar(by_track.get((t.artist_key, t.title_norm), 0), t.score or 0)

    # Only hits are asked about, whatever the level: some by their first line (the biggest).
    levels = quiz.hits(
        lyric_tracks,
        familiar,
        lambda t: (t.artist_item_key, quiz.folded(t.title)),
        {key: artist.familiar for key, artist in data.artists.items()},
    )
    asked: list[quiz.Fixed] = list(levels) if level == "adaptive" else [level]
    each = LYRIC_SUBJECTS // len(asked)
    subjects: list[Any] = []
    opening: set[int] = set()
    hardness: dict[int, float] = {}
    for one in asked:
        known = levels[one]
        first = quiz.openings(known)
        starts = rng.sample(first, min(len(first), each // 2))
        opening |= {t.item_key for t in starts}
        more = [t for t in known if t.item_key not in opening]
        subjects += starts + rng.sample(more, min(len(more), each - each // 2))
        low = list(levels).index(one)
        hardness |= {t.item_key: (low + i / len(known)) / len(levels) for i, t in enumerate(known)}
    # Wrong choices: the same artists' other tracks first, then any.
    keys = {t.item_key for t in subjects}
    artists_asked = {t.artist_item_key for t in subjects}
    rest = [t for t in lyric_tracks if t.item_key not in keys]
    rng.shuffle(rest)
    same: dict[int, list[Any]] = defaultdict(list)
    others: list[Any] = []
    for t in rest:
        if t.artist_item_key not in artists_asked:
            others.append(t)
        elif len(same[t.artist_item_key]) < LYRIC_SAME:
            same[t.artist_item_key].append(t)
    wrong = [t for theirs in same.values() for t in theirs] + others[:LYRIC_OTHERS]
    chosen = {t.media_file_id: t for t in subjects + wrong}
    thumbs = dict(
        (
            await db.execute(
                select(Track.item_key, Track.thumb).where(
                    Track.library_id == library_id,
                    Track.item_key.in_([t.item_key for t in chosen.values()]),
                )
            )
        ).all()
    )
    texts = await db.execute(
        select(
            TrackLyrics.media_file_id,
            TrackLyrics.existing_txt,
            TrackLyrics.existing_lrc,
            TrackLyrics.existing_embedded,
            TrackLyrics.plain,
            TrackLyrics.synced,
        ).where(TrackLyrics.media_file_id.in_(list(chosen)))
    )
    for row in texts.all():
        t = chosen[row.media_file_id]
        if lyrics := _lyrics_text(row):
            data.tracks.append(
                quiz.TrackFacts(
                    key=t.item_key,
                    title=t.title,
                    artist=t.artist_item_key,
                    thumb=thumbs.get(t.item_key),
                    lyrics=lyrics,
                    familiar=familiar(t),
                    opening=t.item_key in opening,
                    hardness=hardness.get(t.item_key),
                )
            )
    data.lyric_subjects = keys
    return data


async def _sounds(
    db: AsyncSession,
    user: User,
    conn: LibraryConnection,
    data: quiz.QuizData,
    by_track: dict[Any, int],
) -> None:
    """The hits whose intro can be played backwards: long enough, with a file."""
    state, cond, where = visible(Track, user.id, conn, mine=True)
    tracks = (
        await db.execute(
            select(
                Track.item_key,
                Track.title,
                Track.artist_item_key,
                Track.artist_key,
                Track.title_norm,
                Track.score,
                Track.duration_ms,
            )
            .join(state, cond)
            .where(*where, Track.part_key.is_not(None), Track.duration_ms >= SOUND_LEAST_MS)
        )
    ).all()

    def familiar(t: Any) -> quiz.Familiar:
        return quiz.Familiar(by_track.get((t.artist_key, t.title_norm), 0), t.score or 0)

    levels = quiz.hits(
        [t for t in tracks if t.artist_item_key in data.artists],
        familiar,
        lambda t: (t.artist_item_key, quiz.folded(t.title)),
        {key: artist.familiar for key, artist in data.artists.items()},
    )
    data.sounds = [
        quiz.SoundFacts(t.item_key, t.title, t.artist_item_key, level, familiar(t), t.duration_ms)
        for level, known in levels.items()
        for t in known
    ]


async def _tracklists(db: AsyncSession, library_id: int, data: quiz.QuizData) -> None:
    """The tracks of well-known artists' studio albums, for the artists with enough of them. An
    album with a gap in its track numbers has tracks missing, so what isn't on it isn't known."""
    theirs: dict[int, list[int]] = defaultdict(list)
    for album in data.covers_and_albums():
        theirs[album.artist].append(album.key)
    artists = data.stars(lambda a: len(theirs.get(a.key, ())) >= quiz.CHOICES)
    keys = [k for a in artists for k in theirs[a.key]]
    found: dict[int, list[Any]] = defaultdict(list)
    for start in range(0, len(keys), 5000):
        rows = await db.execute(
            select(
                Track.album_item_key, Track.disc, Track.number, Track.title, Track.title_core
            ).where(
                Track.library_id == library_id, Track.album_item_key.in_(keys[start : start + 5000])
            )
        )
        for row in rows.all():
            found[row.album_item_key].append(row)
    for key, tracks in found.items():
        numbers: dict[int, set[int]] = defaultdict(set)
        for t in tracks:
            numbers[t.disc or 1].add(t.number or 0)
        whole = set(numbers) == set(range(1, len(numbers) + 1)) and all(
            n == set(range(1, len(n) + 1)) for n in numbers.values()
        )
        if whole and len(tracks) >= TRACKS_LEAST:
            data.tracklists[key] = tuple(
                (t.title, quiz.folded(t.title_core or t.title)) for t in tracks
            )


async def _originals(
    db: AsyncSession,
    user: User,
    conn: LibraryConnection,
    data: quiz.QuizData,
    by_track: dict[Any, int],
) -> None:
    """The covers whose original artist is known, a song once for each artist: the best known."""
    state, cond, where = visible(Track, user.id, conn, mine=True)
    rows = await db.execute(
        select(
            Track.item_key,
            Track.title,
            Track.artist_item_key,
            Track.artist_key,
            Track.title_norm,
            Track.score,
            Track.cover_of,
        )
        .join(state, cond)
        .where(*where, Track.cover_of.is_not(None), Track.original_title.is_(None))
        .order_by(Track.score.desc().nulls_last(), Track.item_key)
        .limit(ORIGINALS_MOST)
    )
    seen: set[tuple[int, str]] = set()
    for t in rows.all():
        artist = data.artists.get(t.artist_item_key)
        song = (t.artist_item_key, quiz.folded(t.title_norm))
        if artist is None or song in seen or not t.cover_of.strip():
            continue
        if normalise_artist(t.cover_of) == normalise_artist(artist.title):
            continue
        seen.add(song)
        data.originals.append(
            quiz.OriginalFacts(
                key=t.item_key,
                title=t.title,
                artist=artist.title,
                original=t.cover_of.strip(),
                familiar=quiz.Familiar(by_track.get((t.artist_key, t.title_norm), 0), t.score or 0),
            )
        )


async def _history(
    db: AsyncSession, user: User, data: quiz.QuizData, name_keys: dict[int, str]
) -> None:
    """The player's own scrobbles: the artists they've scrobbled most, by year and ever, the
    tracks, and the artists by when they were first scrobbled. Only artists in the library (they
    have a picture), and only years that are over."""
    by_name = {name: data.artists[key] for key, name in name_keys.items() if key in data.artists}
    mine = (Listen.user_id == user.id, Listen.duplicate_of.is_(None))
    year = cast(func.extract("year", Listen.listened_at), Integer)
    this_year = dt.datetime.now(dt.UTC).year

    def artist(name: str) -> quiz.Choice:
        return quiz.Choice(label=by_name[name].title, picture=by_name[name].thumb)

    def ask(name: str, prompt: str, entries: list[quiz.Scrobbled], *, first: bool = False) -> None:
        """Up to HISTORY_EACH questions from a list, from its top down."""
        listed = tuple(entries[:HISTORY_LIST])
        last = min(HISTORY_EACH, len(listed) - quiz.CHOICES + 1)
        data.history += [
            quiz.HistoryFacts(name, prompt, listed, at, first) for at in range(max(0, last))
        ]

    rows = (
        await db.execute(
            select(
                Listen.artist_key,
                year.label("year"),
                func.count().label("n"),
                func.min(Listen.listened_at).label("first"),
            )
            .where(*mine, Listen.listened_at >= HISTORY_FROM)
            .group_by(Listen.artist_key, year)
        )
    ).all()
    years: dict[int, dict[str, int]] = defaultdict(dict)
    ever: Counter[str] = Counter()
    firsts: dict[str, dt.datetime] = {}
    for r in rows:
        if r.artist_key not in by_name:
            continue
        years[r.year][r.artist_key] = r.n
        ever[r.artist_key] += r.n
        firsts[r.artist_key] = min(firsts.get(r.artist_key, r.first), r.first)

    def most(counts: Mapping[str, int]) -> list[quiz.Scrobbled]:
        ranked = sorted(counts.items(), key=lambda c: (-c[1], c[0]))
        return [quiz.Scrobbled(artist(k), n) for k, n in ranked if n >= SCROBBLES_LEAST]

    for y, counts in sorted(years.items()):
        if y < this_year:
            ask(f"artists:{y}", f"Who did you scrobble most in {y}?", most(counts))
    ask("artists", "Who have you scrobbled most?", most(ever))
    # (Only artists they've come back to: nobody remembers a single scrobble.)
    known = [k for k, n in ever.items() if n >= FIRST_LEAST]
    ask(
        "first",
        "Who did you scrobble first?",
        [
            quiz.Scrobbled(artist(k), firsts[k].timestamp() / 86_400)
            for k in sorted(known, key=lambda k: firsts[k])
        ],
        first=True,
    )

    count = func.count()
    ranked = (
        select(
            Listen.artist_key,
            Listen.track_key,
            func.max(Listen.track_name).label("title"),
            year.label("year"),
            count.label("n"),
            func.row_number().over(partition_by=year, order_by=count.desc()).label("place"),
        )
        .where(*mine, Listen.listened_at >= HISTORY_FROM, year < this_year)
        .group_by(Listen.artist_key, Listen.track_key, year)
        .having(count >= SCROBBLES_LEAST)
        .subquery()
    )
    tracks: dict[int, list[quiz.Scrobbled]] = defaultdict(list)
    for t in (
        await db.execute(
            select(ranked)
            .where(ranked.c.place <= HISTORY_LIST)
            .order_by(ranked.c.year, ranked.c.place)
        )
    ).all():
        if t.artist_key in by_name:
            choice = quiz.Choice(label=t.title, sub=by_name[t.artist_key].title)
            tracks[t.year].append(quiz.Scrobbled(choice, t.n))
    for y, entries in tracks.items():
        ask(f"tracks:{y}", f"Which track did you scrobble most in {y}?", entries)


async def _number_ones(
    db: AsyncSession, user: User, data: quiz.QuizData, by_artist: dict[Any, int]
) -> None:
    """The number ones of the charts the player has in Today in music (Play's widget, which
    has them read from Wikipedia's lists), with where each run ends: the next one's week. The
    latest of each chart isn't asked about (it may not have ended), and nor is a run of a year
    or more (more likely a gap in the list); they still count for what was at number one when.
    How familiar: the player's scrobbles of its artists, and its weeks at number one."""
    charts = Preferences.model_validate(user.preferences or {}).today_charts
    if not charts:
        return
    rows = (
        await db.scalars(
            select(NumberOne)
            .where(NumberOne.chart.in_(charts))
            .order_by(NumberOne.chart, NumberOne.starts)
        )
    ).all()
    today = dt.datetime.now(dt.UTC).date()
    for i, row in enumerate(rows):
        after = rows[i + 1] if i + 1 < len(rows) else None
        names = frozenset(k for n in split_artists(row.artist) if (k := normalise_artist(n)))
        if not names or not row.title.strip():
            continue
        latest = after is None or after.chart != row.chart
        if after is None or latest:
            ends = max(today, row.starts + dt.timedelta(days=1))
        else:
            ends = after.starts
        data.number_ones.append(
            quiz.NumberOneFacts(
                chart=row.chart,
                starts=row.starts,
                ends=ends,
                title=row.title,
                artist=row.artist,
                names=names,
                familiar=quiz.Familiar(
                    max(by_artist.get(n, 0) for n in names), (ends - row.starts).days // 7
                ),
                asked=not latest and ends - row.starts < LONGEST_RUN,
            )
        )


@router.get("/kinds", response_model=list[QuizKindOut])
async def quiz_kinds(
    library_id: int,
    db: DbDep,
    user: UserDep,
    newer: Annotated[list[str], Query(max_length=20)] = [],  # noqa: B006 - never changed
) -> list[QuizKindOut]:
    """Each kind of question: what there is to ask about, and what it needs first. `newer`: as
    for a game, the newer kinds the app can show; others are left out."""
    conn = await get_connection(db, user, library_id)
    data = await load(db, user, conn, None, random.Random(), newer)  # noqa: S311 - a game
    return [QuizKindOut(kind=k, have=data.have(k), need=quiz.NEEDS[k]) for k in data.kinds]


@router.post(
    "",
    response_model=QuizOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("quiz", limit=30, window=60)],
)
async def start_quiz(library_id: int, body: QuizIn, db: DbDep, user: UserDep) -> QuizOut:
    """A new game: ten questions at the level asked for, without their answers. An adaptive
    game starts with one, at the player's level from their last adaptive game; each answer
    brings the next. Taking turns (`players`): `each` questions for each of them, in turn
    (an adaptive one starts everyone at the same level, and follows each on their own)."""
    conn = await get_connection(db, user, library_id)
    rng = random.Random()  # noqa: S311 - a game, not a secret
    # (Taking turns, nothing's asked about the signed-in player's own scrobbles.)
    newer = set(body.newer) - set(quiz.ALONE if body.players else ())
    data = await load(db, user, conn, body.level, rng, newer)
    each = (body.each or EACH) if body.players else None
    count = len(body.players) * each if body.players and each else quiz.QUESTIONS
    bank: list[dict[str, Any]] | None = None
    skill: float | None = None
    if body.level == "adaptive":
        bank = [_stored(q) for q in quiz.make_bank(data, rng)]
        enough = len(bank) >= count
        if not body.players:
            skill = await _last_skill(db, user.id)
        start_at = quiz.ADAPTIVE_START if skill is None else skill
        skill = None if body.players else start_at
        first = quiz.pick_next(bank, start_at, []) if enough else None
        stored = [bank.pop(first)] if first is not None else []
    else:
        stored = [_stored(q) for q in quiz.make_quiz(data, body.level, rng, count=count)]
        enough = len(stored) >= count
    if not enough:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "There isn't enough to ask about in this library yet."
        )
    await _let_go(db, user.id)
    game = QuizGame(
        user_id=user.id,
        library_id=conn.library_id,
        level=body.level,
        questions=stored,
        answers=[],
        score=0,
        correct=0,
        bank=bank,
        skill=skill,
        players=body.players,
        each=each,
    )
    db.add(game)
    await db.commit()
    return QuizOut(
        id=game.id,
        level=body.level,
        seconds=quiz.SECONDS,
        count=count,
        questions=[_public(q) for q in stored],
        skill=skill,
        players=body.players,
    )


async def _last_skill(db: AsyncSession, user_id: int) -> float | None:
    """The player's adaptive level after their latest adaptive game (played alone)."""
    return await db.scalar(
        select(QuizGame.skill)
        .where(
            QuizGame.user_id == user_id,
            QuizGame.level == "adaptive",
            QuizGame.skill.is_not(None),
            QuizGame.players.is_(None),
        )
        .order_by(QuizGame.started_at.desc())
        .limit(1)
    )


async def _let_go(db: AsyncSession, user_id: int) -> None:
    """Games that never will count: unfinished here for a day, or a pack's unplayed in time."""
    await db.execute(
        delete(QuizGame).where(
            QuizGame.user_id == user_id,
            QuizGame.finished_at.is_(None),
            or_(
                and_(QuizGame.kept_until.is_(None), QuizGame.started_at < func.now() - UNFINISHED),
                QuizGame.kept_until < func.now(),
            ),
        )
    )


@router.post(
    "/packs",
    response_model=QuizPackOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("quiz-pack", limit=10, window=60)],
)
async def make_pack(library_id: int, body: QuizPackIn, db: DbDep, user: UserDep) -> QuizPackOut:
    """Games to play offline (the iPhone app): each with its answers, for the phone to mark
    itself, and the rules to play by. Played, a game's answers come back with `…/played`, and
    it counts like any other. Unplayed games are kept for 30 days; a player keeps at most 30,
    so making more lets the oldest go."""
    conn = await get_connection(db, user, library_id)
    rng = random.Random()  # noqa: S311 - a game, not a secret
    data = await load(db, user, conn, body.level, rng, set(body.newer) - {"backwards"})
    made: list[list[dict[str, Any]]] = []
    for _ in range(body.games):
        if body.level == "adaptive":
            questions = [_stored(q) for q in quiz.make_bank(data, rng)]
        else:
            questions = [_stored(q) for q in quiz.make_quiz(data, body.level, rng)]
        if len(questions) < quiz.QUESTIONS:
            break
        made.append(questions)
    if not made:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "There isn't enough to ask about in this library yet."
        )
    await _let_go(db, user.id)
    kept = list(
        await db.scalars(
            select(QuizGame.id)
            .where(
                QuizGame.user_id == user.id,
                QuizGame.kept_until.is_not(None),
                QuizGame.finished_at.is_(None),
            )
            .order_by(QuizGame.started_at.desc(), QuizGame.id.desc())
        )
    )
    if len(kept) + len(made) > PACK_MOST:
        gone = kept[max(0, PACK_MOST - len(made)) :]
        await db.execute(delete(QuizGame).where(QuizGame.id.in_(gone)))
    until = dt.datetime.now(dt.UTC) + PACK_KEPT
    games = [
        QuizGame(
            user_id=user.id,
            library_id=conn.library_id,
            level=body.level,
            # (An adaptive game's questions are its bank until it's played.)
            questions=[] if body.level == "adaptive" else questions,
            bank=questions if body.level == "adaptive" else None,
            answers=[],
            score=0,
            correct=0,
            kept_until=until,
        )
        for questions in made
    ]
    db.add_all(games)
    skill = await _last_skill(db, user.id) if body.level == "adaptive" else None
    await db.commit()
    shown = [q for questions in made for q in questions]
    choices = [c for q in shown for c in q["choices"]]
    return QuizPackOut(
        games=[
            QuizPackGameOut(
                id=game.id,
                level=body.level,
                questions=[_packed(q) for q in questions],
                kept_until=until,
            )
            for game, questions in zip(games, made, strict=True)
        ],
        skill=(quiz.ADAPTIVE_START if skill is None else skill)
        if body.level == "adaptive"
        else None,
        rules=QuizPackRules(
            questions=quiz.QUESTIONS,
            seconds=quiz.SECONDS,
            right=quiz.RIGHT,
            speed=quiz.SPEED,
            adaptive_start=quiz.ADAPTIVE_START,
            adaptive_down=quiz.ADAPTIVE_DOWN,
            adaptive_up=round(quiz.ADAPTIVE_UP, 4),
            quick=quiz.QUICK,
            quick_up=round(quiz.QUICK_UP, 4),
            kind_asked=quiz.KIND_ASKED,
        ),
        pictures=sorted(
            {q["picture"] for q in shown if q.get("picture")}
            | {c["picture"] for c in choices if c.get("picture")}
        ),
        photos=sorted({c["photo"] for c in choices if c.get("photo")}),
    )


def _packed(stored: dict[str, Any]) -> QuizPackQuestionOut:
    """A kept question as a pack has it: with its answer, and how hard it is."""
    return QuizPackQuestionOut.model_validate(
        {k: stored.get(k) for k in (*PUBLIC, "answer", "hardness")}
    )


@games_router.post("/{game_id}/played", response_model=QuizPlayedOut)
async def played(game_id: int, body: QuizPlayedIn, db: DbDep, user: UserDep) -> QuizPlayedOut:
    """A pack's game, played offline: all its answers at once. Marked here again, by the same
    rules as the phone's, and counted like a game played here, when it was finished. Sent
    twice, it's 409 the second time; let go (over 30 days, or past the 30 kept), 404."""
    game = await db.get(QuizGame, game_id, with_for_update=True)
    if game is None or game.user_id != user.id or game.kept_until is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such game")
    if game.finished_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That game has been sent.")
    adaptive = game.level == "adaptive"
    pool = list(game.bank or []) if adaptive else game.questions
    picked = [a.question for a in body.answers]
    in_order = picked == list(range(len(pool)))[: len(picked)]
    if (
        len(picked) != quiz.QUESTIONS
        or any(i >= len(pool) for i in picked)
        or len(set(picked)) != len(picked)
        or (not adaptive and not in_order)
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"A game's {quiz.QUESTIONS} answers, each to one of its questions"
            + ("." if adaptive else ", in order."),
        )
    skill = (quiz.ADAPTIVE_START if body.skill is None else body.skill) if adaptive else None
    answers: list[dict[str, Any]] = []
    for a in body.answers:
        question = pool[a.question]
        correct = a.choice is not None and a.choice == question["answer"]
        ms = min(a.ms, quiz.SECONDS * 1000)
        answers.append(
            {"choice": a.choice, "ms": ms, "correct": correct, "points": quiz.points(correct, ms)}
        )
        if skill is not None:
            skill = quiz.next_level(skill, correct, ms)
    now = dt.datetime.now(dt.UTC)
    finished = min(max(body.finished_at, game.started_at), now)
    game.questions = [pool[i] for i in picked]
    game.bank = None
    game.answers = answers
    game.score = sum(int(a["points"]) for a in answers)
    game.correct = sum(int(a["correct"]) for a in answers)
    game.skill = skill
    game.started_at = max(
        game.started_at, finished - dt.timedelta(seconds=quiz.SECONDS * len(answers))
    )
    game.finished_at = finished
    await db.commit()
    return QuizPlayedOut(score=game.score, correct=game.correct, skill=skill)


def _count(game: QuizGame) -> int:
    """How many questions the game has."""
    return len(game.players) * game.each if game.players and game.each else quiz.QUESTIONS


def quiz_scores(game: QuizGame) -> list[int] | None:
    """Taking turns: each player's points so far, in their order."""
    if not game.players:
        return None
    n = len(game.players)
    scores = [0] * n
    for i, a in enumerate(game.answers):
        scores[i % n] += int(a["points"])
    return scores


def _player_skill(game: QuizGame, player: int) -> float:
    """Taking turns, adaptive: a player's level after their latest answer."""
    n = len(game.players or [])
    mine = [a for i, a in enumerate(game.answers) if i % n == player and "skill" in a]
    return float(mine[-1]["skill"]) if mine else quiz.ADAPTIVE_START


def _stored(q: quiz.Question) -> dict[str, Any]:
    """A question as a game keeps it: with its answer, subject, and how hard it is."""
    return {**q.public(), "answer": q.answer, "subject": q.subject, "hardness": q.hardness}


def _public(stored: dict[str, Any]) -> QuizQuestionOut:
    """A kept question as the player sees it: without the answer."""
    return QuizQuestionOut.model_validate(
        {k: stored.get(k) for k in PUBLIC} | {"sound": bool(stored.get("sound"))}
    )


@games_router.get(
    "/{game_id}/questions/{question}/sound.m4a",
    response_class=FileResponse,
    responses={200: {"content": {"audio/mp4": {}}}},
)
async def question_sound(
    game_id: int,
    question: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> FileResponse:
    """A question's sound (AAC): a track's intro, backwards. The first time it's asked for
    takes a few seconds, so ask before the question shows. Its address doesn't say which
    track it is."""
    game = await db.get(QuizGame, game_id)
    if game is None or game.user_id != user.id or not 0 <= question < len(game.questions):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such question")
    if game.library_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The library is gone.")
    asked = game.questions[question]
    if not asked.get("sound"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This question has no sound.")
    conn = await get_connection(db, user, game.library_id)
    track = await visible_track(db, user, conn, int(asked["subject"].partition(":")[2]))
    try:
        path = await previews.get_backwards(
            db, settings, playing_client(conn, cipher, settings, http), track
        )
    except previews.PreviewError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return FileResponse(
        path, media_type="audio/mp4", headers={"Cache-Control": "private, max-age=3600"}
    )


@games_router.post("/{game_id}/answers", response_model=QuizAnswerOut)
async def answer(game_id: int, body: QuizAnswerIn, db: DbDep, user: UserDep) -> QuizAnswerOut:
    """One answer, in order: whether it's right, the right choice, and the points."""
    game = await db.get(QuizGame, game_id, with_for_update=True)
    if game is None or game.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such game")
    if game.kept_until is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That game is played offline.")
    if game.finished_at is not None or body.question != len(game.answers):
        raise HTTPException(status.HTTP_409_CONFLICT, "That question has been answered.")
    question = game.questions[body.question]
    correct = body.choice is not None and body.choice == question["answer"]
    ms = min(body.ms, quiz.SECONDS * 1000)
    got = quiz.points(correct, ms)
    given: dict[str, Any] = {"choice": body.choice, "ms": ms, "correct": correct, "points": got}
    n = len(game.players) if game.players else 0
    if game.level == "adaptive" and n:
        # Each player's own level, kept with their answers.
        given["skill"] = quiz.next_level(_player_skill(game, body.question % n), correct, ms)
    game.answers = [*game.answers, given]
    game.score += got
    game.correct += int(correct)
    following: dict[str, Any] | None = None
    if game.level == "adaptive":
        if n:
            next_skill = _player_skill(game, len(game.answers) % n)
        else:
            level = quiz.ADAPTIVE_START if game.skill is None else game.skill
            game.skill = next_skill = quiz.next_level(level, correct, ms)
        bank = list(game.bank or [])
        pick = None
        if len(game.answers) < _count(game):
            pick = quiz.pick_next(bank, next_skill, [q["kind"] for q in game.questions])
        if pick is not None:
            following = bank.pop(pick)
            game.questions = [*game.questions, following]
        game.bank = bank
    finished = len(game.answers) == len(game.questions)
    if finished:
        game.finished_at = dt.datetime.now(dt.UTC)
        game.bank = None
    await db.commit()
    return QuizAnswerOut(
        correct=correct,
        answer=question["answer"],
        points=got,
        score=game.score,
        finished=finished,
        next=_public(following) if following else None,
        skill=game.skill,
        scores=quiz_scores(game),
    )


@games_router.get("/leaderboard", response_model=list[QuizLeaderboardRow])
async def quiz_leaderboard(
    db: DbDep, user: UserDep, level: QuizLevel | None = None
) -> list[QuizLeaderboardRow]:
    """Everyone's finished games on this server (at one level, or all): the most points
    first, with their best and latest game."""
    # (A game played taking turns isn't one player's: it counts among the parties only.)
    filters: list[ColumnElement[bool]] = [
        QuizGame.finished_at.is_not(None),
        QuizGame.players.is_(None),
    ]
    if level:
        filters.append(QuizGame.level == level)
    totals = await db.execute(
        select(
            User.id,
            User.username,
            User.thumb_url,
            func.sum(QuizGame.score),
            func.count(),
            func.sum(QuizGame.correct),
            func.sum(func.jsonb_array_length(QuizGame.questions)),
            func.max(QuizGame.score),
        )
        .join(QuizGame, QuizGame.user_id == User.id)
        .where(*filters)
        .group_by(User.id)
    )
    newest = (
        select(
            QuizGame.user_id,
            QuizGame.score,
            QuizGame.finished_at,
            func.row_number()
            .over(partition_by=QuizGame.user_id, order_by=QuizGame.finished_at.desc())
            .label("n"),
        )
        .where(*filters)
        .subquery()
    )
    latest = {
        row.user_id: row
        for row in (
            await db.execute(
                select(newest.c.user_id, newest.c.score, newest.c.finished_at).where(
                    newest.c.n == 1
                )
            )
        ).all()
    }
    rows = []
    for user_id, name, thumb, points, games, correct, questions, best in totals.all():
        last = latest.get(user_id)
        rows.append(
            QuizLeaderboardRow(
                user_id=user_id,
                username=name,
                thumb_url=thumb,
                you=user_id == user.id,
                points=int(points or 0),
                games=int(games or 0),
                correct=int(correct or 0),
                questions=int(questions or 0),
                best_score=int(best or 0),
                last_score=int(last.score) if last else None,
                last_played_at=last.finished_at if last else None,
            )
        )
    rows.sort(key=lambda r: (-r.points, -r.best_score, r.username.lower()))
    return rows
