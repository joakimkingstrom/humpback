"""Turning a playlist definition into songs, plus the helpers the builder UI uses."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import null, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, sonic_instruments, sonic_region
from humpback.config import get_settings
from humpback.db.models.library import TrackAnalysis
from humpback.history.insights import forgotten_keys, long_unheard_keys
from humpback.library.copies import BEST_FIRST, WHOSE
from humpback.library.queries import LONG_ENOUGH, is_short
from humpback.playlists.definition import Definition, Dials, NewAlbums
from humpback.playlists.energy import energies, song_energy
from humpback.playlists.hits import Place, add_places, popularity_weights
from humpback.ratings import scale as rating_scale
from humpback.ratings.scale import RatingScale
from humpback.sync.parse import normalise_artist
from humpback.tags.read import LYRICS_READER

# Songs released more than once count once (the artist's own release before a compilation,
# then the earliest: humpback.library.copies); a song's rating is its
# best-rated release's. Popularity rank is within each artist (0 = most popular).
_SONGS = f"""
    WITH songs AS (
        SELECT t.item_key, t.title, t.artist_item_key, t.album_item_key,
               t.duration_ms, coalesce(t.score, 0) AS popularity,
               coalesce(t.original_title, ar.title) AS artist_name, al.title AS album_title,
               al.thumb,
               max(s.user_rating) FILTER (WHERE {LONG_ENOUGH}) OVER song AS rating,
               row_number() OVER (
                   song ORDER BY NOT {LONG_ENOUGH}, {BEST_FIRST}, al.year NULLS LAST, t.item_key
               ) AS release,
               t.item_key = ANY(:tracks) AS chosen,
               t.item_key = ANY(:fresh) AS fresh,
               cardinality(CAST(:tags AS integer[])) = 0 OR EXISTS (
                   SELECT 1 FROM item_tags it
                   WHERE it.library_id = t.library_id AND it.tag_id = ANY(CAST(:tags AS integer[]))
                     AND it.item_key IN (t.album_item_key, t.artist_item_key)
               ) AS tagged,
               EXISTS (
                   SELECT 1 FROM song_covers c
                   WHERE c.artist_key = t.artist_key AND c.title_norm = t.title_norm
                     AND c.status = 'cover'
               ) AS cover,
               (SELECT min(CASE m.lyrics WHEN 'word' THEN 0 WHEN 'synced' THEN 1
                                         WHEN 'plain' THEN 2 END)
                FROM media_files m
                WHERE m.library_id = t.library_id AND m.item_key = t.item_key
                  AND m.reader >= :lyrics_reader AND m.error IS NULL) AS lyrics_rank
        FROM tracks t
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
        LEFT JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
        LEFT JOIN artists ar ON ar.library_id = t.library_id AND ar.item_key = t.artist_item_key
        WHERE t.library_id = :library_id AND t.section_key = ANY(:sections)
          AND (:whole OR t.artist_item_key = ANY(:artists) OR t.item_key = ANY(:tracks)
               OR t.item_key = ANY(:found) OR t.item_key = ANY(:fresh))
        WINDOW song AS (PARTITION BY {WHOSE}, t.title_norm)
    ),
    ranked AS (
        SELECT *, percent_rank() OVER (
            PARTITION BY artist_item_key ORDER BY popularity DESC, item_key
        ) AS pct
        FROM songs WHERE release = 1 OR chosen OR fresh
    )
    SELECT * FROM ranked
"""  # noqa: S608


# Each recently added album's most popular songs (then your rating, then album order: new
# albums often have no popularity yet). A new album's songs are its own, not an earlier
# release of the same song.
_FRESH = f"""
    SELECT item_key FROM (
        SELECT t.item_key, row_number() OVER (
                   PARTITION BY t.album_item_key
                   ORDER BY coalesce(t.score, 0) DESC, s.user_rating DESC NULLS LAST,
                            t.disc NULLS LAST, t.number NULLS LAST, t.item_key
               ) AS n
        FROM tracks t
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
        JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
        WHERE t.library_id = :library_id AND t.section_key = ANY(:sections)
          AND al.added_at >= :since AND {LONG_ENOUGH}
    ) ranked
    WHERE n <= :per_album
"""  # noqa: S608


# Songs whose title has the word somewhere (narrowed down further in Python).
_WORDS = """
    SELECT t.item_key, t.title
    FROM tracks t
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
    WHERE t.library_id = :library_id AND t.section_key = ANY(:sections)
      AND t.title ILIKE ANY(:likes)
"""


# Every song that's a cover (by Cover songs).
_COVERS = """
    SELECT t.item_key
    FROM tracks t
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
    JOIN song_covers c
      ON c.artist_key = t.artist_key AND c.title_norm = t.title_norm AND c.status = 'cover'
    WHERE t.library_id = :library_id AND t.section_key = ANY(:sections)
"""


async def cover_keys(
    db: AsyncSession, user_id: int, library_id: int, sections: list[str]
) -> list[int]:
    """Every cover song in the libraries."""
    rows = await db.scalars(
        text(_COVERS), {"user_id": user_id, "library_id": library_id, "sections": sections}
    )
    return list(rows)


async def title_word_keys(
    db: AsyncSession, user_id: int, library_id: int, sections: list[str], wanted: list[str]
) -> list[int]:
    """The songs with one of these words in their title, as the word cloud counts words."""
    from humpback.library_stats import words_in

    folded = {w.casefold() for w in wanted}
    rows = await db.execute(
        text(_WORDS),
        {
            "user_id": user_id,
            "library_id": library_id,
            "sections": sections,
            "likes": [f"%{w}%" for w in wanted],
        },
    )
    return [key for key, title in rows.all() if words_in(title) & folded]


async def new_album_keys(
    db: AsyncSession,
    user_id: int,
    library_id: int,
    sections: list[str],
    new: NewAlbums,
    now: dt.datetime | None = None,
) -> list[int]:
    """The best songs of the albums added in the last `new.days` days."""
    since = (now or dt.datetime.now(dt.UTC)) - dt.timedelta(days=new.days)
    rows = await db.scalars(
        text(_FRESH),
        {
            "user_id": user_id,
            "library_id": library_id,
            "sections": sections,
            "since": since,
            "per_album": new.per_album,
        },
    )
    return list(rows)


@dataclass
class Song:
    item_key: int
    title: str
    artist_key: int | None
    artist: str | None
    album: str | None
    thumb: str | None
    duration_ms: int | None
    popularity: float  # its score, 0 to 100 (humpback.sync.places)
    rating: float | None
    album_key: int | None = None
    # Within its artist's songs: 0 the most popular, 1 the least.
    pct: float = 0.0
    # -1 very calm ... 1 fast and loud; None when nothing says (only worked out for the dial).
    energy: float | None = None
    # -1 very soft ... 1 very heavy; None for a song without a place (as above).
    heavy: float | None = None
    # The same on the server's own dials that are turned, by slug (those it has a place on).
    own: dict[str, float] = field(default_factory=dict)
    # -1 the person's lowest rated ... 1 their favourites, as they rate (humpback.ratings.scale);
    # None: from `rating`, as stars.
    liking: float | None = None
    # Its place among its artist's songs, for the popularity dial (humpback.playlists.hits; only
    # worked out for the dial).
    place: Place | None = None
    # How big a crowd its artist would draw: -1 the least known here ... 1 the best known.
    crowd: float | None = None


# The best lyrics a song's files must have for each choice (0 word-synced, 1 synced, 2 plain).
_LYRICS_AT_MOST = {"with": 2, "synced": 1, "word": 0}


def _passes(row: Any, d: Definition) -> bool:
    if row.chosen:
        return True
    r = d.rules
    if not row.tagged:
        return False
    if (r.covers == "only" and not row.cover) or (r.covers == "none" and row.cover):
        return False
    if r.lyrics != "any" and (
        row.lyrics_rank is None or row.lyrics_rank > _LYRICS_AT_MOST[r.lyrics]
    ):
        return False
    checks = []
    if r.min_rating is not None:
        checks.append(
            (row.rating is not None and row.rating >= r.min_rating)
            or (row.rating is None and r.include_unrated)
        )
    if r.top_percent is not None:
        # percent_rank is 0 for the most popular song, 1 for the least.
        checks.append(row.pct * 100 < r.top_percent or row.pct == 0)
    if not checks:
        return True
    return all(checks) if r.op == "AND" else any(checks)


async def matching_songs(
    db: AsyncSession,
    *,
    user_id: int,
    library_id: int,
    sections: list[str],
    d: Definition,
    short: bool | None = None,
) -> list[Song]:
    """Every song the definition selects (before the limit), most popular first. `short`:
    whether skits and the like (library.queries.SHORT_MS) are in it. Left out, they aren't
    where it goes by ratings or takes the whole library; those chosen by hand always are."""
    if short is None:
        short = not (d.whole_library or d.dials.rating or d.rules.min_rating is not None)
    # Songs found by a rule rather than chosen (the rules still apply to them).
    found = await forgotten_keys(db, user_id, library_id, sections) if d.forgotten else []
    if d.long_unheard:
        found = [*found, *await long_unheard_keys(db, user_id, library_id, sections)]
    worded = (
        await title_word_keys(db, user_id, library_id, sections, d.title_words)
        if d.title_words
        else []
    )
    fresh = (
        await new_album_keys(db, user_id, library_id, sections, d.new_albums)
        if d.new_albums
        else []
    )
    covers = await cover_keys(db, user_id, library_id, sections) if d.all_covers else []
    if d.sound and d.artists:
        found = [
            *found,
            *await sonic_region.tracks(
                db,
                get_settings().data_dir,
                library_id,
                d.artists,
                d.sound.not_artists,
                d.sound.astray,
            ),
        ]
    wanted = d.rules.instrument
    has = (
        await sonic_instruments.having(db, library_id, wanted.name, wanted.much) if wanted else None
    )
    away = await music_folders.tracks_only_in(db, library_id, d.rules.not_folders)
    rows = await db.execute(
        text(_SONGS),
        {
            "user_id": user_id,
            "library_id": library_id,
            "sections": sections,
            "artists": d.artists,
            "tracks": d.tracks,
            "found": found + worded + covers,
            "fresh": fresh,
            "tags": d.rules.tags,
            "lyrics_reader": LYRICS_READER,
            "whole": d.whole_library,
        },
    )
    scale = await rating_scale.of_user(db, user_id)
    songs = [
        Song(
            item_key=r.item_key,
            title=r.title,
            artist_key=r.artist_item_key,
            artist=r.artist_name,
            album=r.album_title,
            thumb=r.thumb,
            duration_ms=r.duration_ms,
            popularity=r.popularity,
            rating=r.rating,
            album_key=r.album_item_key,
            pct=float(r.pct),
            liking=scale.lean(r.rating),
        )
        for r in rows.all()
        if _passes(r, d)
        and (short or r.chosen or not is_short(r.duration_ms))
        and (has is None or r.chosen or r.item_key in has)
        and (r.chosen or r.item_key not in away)
    ]
    turned = {slug: turn for slug, turn in d.own_dials.items() if turn}
    if (d.dials.energy or d.dials.heavy or turned) and d.order == "random":
        await add_sound(db, library_id, songs, own=bool(turned))
        songs = [s for s in songs if not other_way(s, d.dials, turned)]
    if (d.dials.popularity or d.dials.crowd) and d.order == "random":
        await add_places(db, user_id, library_id, songs)
    if d.order == "listed":  # as the tracks are listed (the rest after them)
        place = {key: i for i, key in enumerate(d.tracks)}
        songs.sort(key=lambda s: (place.get(s.item_key, len(place)), -s.popularity))
    else:
        songs.sort(key=lambda s: (-s.popularity, s.item_key))
    return songs


async def add_sound(
    db: AsyncSession, library_id: int, songs: list[Song], *, own: bool = False
) -> None:
    """Give the songs their energy and how heavy they are. Both are a song's place among the
    library's, from our own analysis of its sound (humpback.sonic_dials), where it has
    one. Energy without a place comes from the library's words for the track, its album and its
    artist, as it always did; heavy has nothing else to go on. `own`: their places on the
    server's own dials too."""
    placed: dict[int, tuple[float | None, float | None]] = {}
    places: dict[int, dict[str, float]] = {}
    keys = [s.item_key for s in songs]
    for start in range(0, len(keys), 20_000):
        has = [TrackAnalysis.energy.is_not(None), TrackAnalysis.heavy.is_not(None)]
        rows = await db.execute(
            select(
                TrackAnalysis.item_key,
                TrackAnalysis.energy,
                TrackAnalysis.heavy,
                TrackAnalysis.own if own else null(),
            ).where(
                TrackAnalysis.library_id == library_id,
                TrackAnalysis.item_key.in_(keys[start : start + 20_000]),
                or_(*has, TrackAnalysis.own.is_not(None)) if own else or_(*has),
            )
        )
        for key, energy, heavy, theirs in rows.all():
            placed[key] = (energy, heavy)
            if theirs:
                places[key] = theirs
    rest = [s for s in songs if placed.get(s.item_key, (None, None))[0] is None]
    words = await energies(
        db,
        library_id,
        [k for s in rest for k in (s.item_key, s.album_key, s.artist_key) if k is not None],
    )
    for s in songs:
        energy, s.heavy = placed.get(s.item_key, (None, None))
        s.own = places.get(s.item_key, {})
        s.energy = (
            energy
            if energy is not None
            else song_energy(
                words.get(s.item_key),
                words.get(s.album_key) if s.album_key is not None else None,
                words.get(s.artist_key) if s.artist_key is not None else None,
            )
        )


def other_way(song: Song, dials: Dials, own: dict[str, int] | None = None) -> bool:
    """Whether a far end of the energy or the heavy dial, or of one of the server's own
    (`own`, by slug), leaves the song out: it's clearly the other way."""
    turns = [(dials.energy, song.energy), (dials.heavy, song.heavy)]
    turns += [(turn, song.own.get(slug)) for slug, turn in (own or {}).items()]
    for turned, value in turns:
        if abs(turned) == 2 and value is not None and value * (1 if turned > 0 else -1) <= -FAR_END:
            return True
    return False


# A song "clearly the other way" for the far ends of the energy and the heavy dial.
FAR_END = 0.15
# How strongly the rating dial leans: at 2, a favourite is e^(2 * 2 * LEAN) (about 25 times)
# likelier than one of the lowest rated.
LEAN = 0.8
# The dials that go by a song's place (-1 to 1, spread evenly over the library): from where a
# song suits a turn of 1 or 2, how gently that begins, and how likely the rest still are.
SUITS_FROM = {1: 0.15, 2: 0.55}
GENTLY = {1: 0.15, 2: 0.1}
REST = {1: 0.1, 2: 0.01}


def suits(value: float | None, turn: int) -> float:
    """How well a song at `value` suits a dial turned to `turn`, 0 to 1: about the upper two
    fifths at 1, the top fifth or so at 2 (the lower, turned the other way). One without a
    place counts as in the middle."""
    by = abs(turn)
    if not by:
        return 1.0
    along = (value or 0.0) * (1 if turn > 0 else -1)
    return REST[by] + (1 - REST[by]) / (1 + math.exp((SUITS_FROM[by] - along) / GENTLY[by]))


def weights(songs: list[Song], dials: Dials, own: dict[str, int] | None = None) -> list[float]:
    """How likely each song is to be picked, by the dials (1 each when they're all at 0).

    Popularity goes by a song's place among its artist's (humpback.playlists.hits); energy,
    heavy, the server's own (`own`, by slug) and the crowd its artist draws by its place among
    the library's (`suits`); rating leans by your ratings, as you rate (unrated in the
    middle)."""
    own = {slug: turn for slug, turn in (own or {}).items() if turn}
    if not dials.any() and not own:
        return [1.0] * len(songs)
    out = popularity_weights(songs, dials.popularity, known=not dials.crowd)
    if turn := dials.crowd:
        out = [w * suits(s.crowd, turn) for w, s in zip(out, songs, strict=True)]
    if turn := dials.energy:
        out = [w * suits(s.energy, turn) for w, s in zip(out, songs, strict=True)]
    if turn := dials.heavy:
        out = [w * suits(s.heavy, turn) for w, s in zip(out, songs, strict=True)]
    for slug, turn in own.items():
        out = [w * suits(s.own.get(slug), turn) for w, s in zip(out, songs, strict=True)]
    if turn := dials.rating:
        likings = [
            s.liking if s.liking is not None else RatingScale().lean(s.rating) for s in songs
        ]
        out = [w * math.exp(LEAN * turn * liking) for w, liking in zip(out, likings, strict=True)]
    return out


# The dials for the type of music (energy, heavy and the server's own) are a rule on a radio, not
# a lean: from where a song may play at a turn of 1 (the upper half) or 2 (the upper quarter).
KEEPS_FROM = {1: 0.0, 2: 0.5}
# With fewer than this left to play, the rule gives way a step at a time, so there's something.
ENOUGH_LEFT = 10
GIVES_WAY = 0.25


def that_can_say(
    songs: list[Song], dials: Dials, own: dict[str, int]
) -> tuple[Dials, dict[str, int]]:
    """The dials without those none of the songs has a place on (not taught yet, taken away, or
    nothing's known of how many listen): they can't say anything, so they're as at 0."""
    off = {
        name: 0
        for name in ("energy", "heavy", "crowd")
        if getattr(dials, name) and all(getattr(s, name) is None for s in songs)
    }
    if dials.popularity and all(s.place is None for s in songs):
        off["popularity"] = 0
    said = {slug: turn for slug, turn in own.items() if turn and any(slug in s.own for s in songs)}
    return dials.model_copy(update=off), said


def keeping(songs: list[Song], dials: Dials, own: dict[str, int] | None = None) -> list[Song]:
    """The songs of the type of music the dials ask for. One without a place on a dial isn't."""
    turns: list[tuple[int, list[float | None]]] = [
        (dials.energy, [s.energy for s in songs]),
        (dials.heavy, [s.heavy for s in songs]),
        *((turn, [s.own.get(slug) for s in songs]) for slug, turn in (own or {}).items()),
    ]
    # How far past where it may play each song is, by the dial it suits the least.
    spare = [math.inf] * len(songs)
    for turn, values in turns:
        if not turn:
            continue
        way, start = (1 if turn > 0 else -1), KEEPS_FROM[abs(turn)]
        spare = [
            min(least, -math.inf if v is None else v * way - start)
            for least, v in zip(spare, values, strict=True)
        ]
    given = 0.0
    while given <= 2:
        kept = [s for s, by in zip(songs, spare, strict=True) if by >= -given]
        if len(kept) >= min(ENOUGH_LEFT, len(songs)):
            return kept
        given += GIVES_WAY
    return songs


def suiting(songs: list[Song], dials: Dials, own: dict[str, int] | None = None) -> list[bool]:
    """Which of the songs suit the dials as they're turned (all, when none is). The rating
    dial has no say: most songs aren't rated."""
    dials = dials.model_copy(update={"rating": 0})
    turned = [dials.popularity, dials.crowd, dials.energy, dials.heavy, *(own or {}).values()]
    least = 0.5 ** sum(1 for turn in turned if turn)
    return [w >= least for w in weights(songs, dials, own)]


def pick(songs: list[Song], d: Definition, rng: Any) -> list[Song]:
    """Apply the order and the limit: the first N (most popular, or as listed), or a random N
    in random order (leaning the way the dials say)."""
    if d.order in ("popular", "listed"):
        return songs[: d.limit] if d.limit else songs
    if d.limit and d.leans() and len(songs) > d.limit:
        # A weighted sample without replacement (Efraimidis and Spirakis): each song's key
        # is u^(1/w), and the highest keys win.
        keyed = [
            (rng.random() ** (1 / w), i) for i, w in enumerate(weights(songs, d.dials, d.own_dials))
        ]
        keyed.sort(reverse=True)
        chosen = [songs[i] for _, i in keyed[: d.limit]]
    else:
        chosen = rng.sample(songs, min(len(songs), d.limit)) if d.limit else list(songs)
    rng.shuffle(chosen)
    return chosen


# --- builder helpers -------------------------------------------------------------------------


_SEARCH_ARTISTS = """
    SELECT ar.item_key, ar.title, ar.thumb
    FROM artists ar
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = ar.library_id AND s.item_key = ar.item_key
    WHERE ar.library_id = :library_id AND ar.section_key = ANY(:sections)
      AND ar.title ILIKE :like ESCAPE '\\'
    ORDER BY (lower(ar.title) = lower(:q)) DESC, ar.score DESC NULLS LAST, ar.title
    LIMIT 8
"""
_SEARCH_TRACKS = """
    SELECT DISTINCT ON (t.artist_item_key, t.title_norm)
           t.item_key, t.title, coalesce(t.original_title, ar.title) AS artist,
           al.thumb, t.score, t.duration_ms
    FROM tracks t
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
    LEFT JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
    LEFT JOIN artists ar ON ar.library_id = t.library_id AND ar.item_key = t.artist_item_key
    WHERE t.library_id = :library_id AND t.section_key = ANY(:sections)
      AND (t.title ILIKE :like ESCAPE '\\'
           OR (:artists_too AND coalesce(t.original_title, ar.title) ILIKE :like ESCAPE '\\'))
    ORDER BY t.artist_item_key, t.title_norm, al.year NULLS LAST
"""


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def search(
    db: AsyncSession,
    *,
    user_id: int,
    library_id: int,
    sections: list[str],
    q: str,
    artists_too: bool = False,
    limit: int = 12,
) -> tuple[list[Any], list[Any]]:
    """Artists by name, and tracks by title (or, `artists_too`, by their artist's name too),
    the most popular first."""
    params = {
        "artists_too": artists_too,
        "user_id": user_id,
        "library_id": library_id,
        "sections": sections,
        "like": _like(q),
        "q": q,
    }
    artists = (await db.execute(text(_SEARCH_ARTISTS), params)).all()
    tracks = (await db.execute(text(_SEARCH_TRACKS), params)).all()
    tracks = sorted(tracks, key=lambda t: -(t.score or 0))[:limit]
    return list(artists), tracks


async def top_artists_for_tag(
    db: AsyncSession, *, user_id: int, library_id: int, sections: list[str], tag_id: int
) -> list[Any]:
    """A genre's, style's or mood's top 10 artists (tagged themselves or on an album), by your
    plays and then popularity."""
    rows = await db.execute(
        text(
            """
            SELECT ar.item_key, ar.title, ar.thumb,
                   greatest(s.view_count, s.listens) AS plays
            FROM artists ar
            JOIN user_item_state s
              ON s.user_id = :user_id AND s.library_id = ar.library_id
             AND s.item_key = ar.item_key
            WHERE ar.library_id = :library_id AND ar.section_key = ANY(:sections)
              AND lower(btrim(ar.title)) NOT IN ('various artists', 'various', 'va')
              AND EXISTS (
                  SELECT 1 FROM item_tags it
                  WHERE it.library_id = ar.library_id AND it.tag_id = :tag_id
                    AND (it.item_key = ar.item_key OR it.item_key IN (
                        SELECT al.item_key FROM albums al
                        WHERE al.library_id = ar.library_id
                          AND al.artist_item_key = ar.item_key
                    ))
              )
            ORDER BY plays DESC, ar.score DESC NULLS LAST, ar.title
            LIMIT 10
            """
        ),
        {"user_id": user_id, "library_id": library_id, "sections": sections, "tag_id": tag_id},
    )
    return list(rows.all())


async def similar_artists(
    db: AsyncSession,
    *,
    user_id: int,
    library_id: int,
    sections: list[str],
    artists: list[int],
    limit: int = 20,
) -> list[Any]:
    """Library artists listed as similar to the chosen ones (shared by most first)."""
    if not artists:
        return []
    rows = await db.execute(
        text(
            "SELECT name, position FROM similar_artists "
            "WHERE library_id = :library_id AND artist_item_key = ANY(:artists)"
        ),
        {"library_id": library_id, "artists": artists},
    )
    score: dict[str, tuple[int, int]] = {}
    for name, position in rows.all():
        key = normalise_artist(name)
        shared, best = score.get(key, (0, position))
        score[key] = (shared + 1, min(best, position))
    if not score:
        return []
    found = await db.execute(
        text(
            """
            SELECT DISTINCT ON (ar.name_key) ar.item_key, ar.title, ar.thumb, ar.name_key
            FROM artists ar
            JOIN user_item_state s
              ON s.user_id = :user_id AND s.library_id = ar.library_id
             AND s.item_key = ar.item_key
            WHERE ar.library_id = :library_id AND ar.section_key = ANY(:sections)
              AND ar.name_key = ANY(:keys) AND NOT (ar.item_key = ANY(:artists))
            ORDER BY ar.name_key, ar.score DESC NULLS LAST
            """
        ),
        {
            "user_id": user_id,
            "library_id": library_id,
            "sections": sections,
            "keys": list(score),
            "artists": artists,
        },
    )
    out = sorted(found.all(), key=lambda r: (-score[r.name_key][0], score[r.name_key][1], r.title))
    return out[:limit]


async def visible_items(
    db: AsyncSession,
    *,
    user_id: int,
    library_id: int,
    sections: list[str],
    artist_keys: list[int],
    track_keys: list[int],
) -> tuple[list[Any], list[Any]]:
    """The given artists and songs, as far as the user can see them (for names and art)."""
    params = {
        "user_id": user_id,
        "library_id": library_id,
        "sections": sections,
        "artists": artist_keys,
        "tracks": track_keys,
    }
    artists = await db.execute(
        text(
            """
            SELECT ar.item_key, ar.title, ar.thumb
            FROM artists ar
            JOIN user_item_state s
              ON s.user_id = :user_id AND s.library_id = ar.library_id
             AND s.item_key = ar.item_key
            WHERE ar.library_id = :library_id AND ar.section_key = ANY(:sections)
              AND ar.item_key = ANY(:artists)
            """
        ),
        params,
    )
    tracks = await db.execute(
        text(
            """
            SELECT t.item_key, t.title, coalesce(t.original_title, ar.title) AS artist,
                   t.artist_item_key, al.thumb
            FROM tracks t
            JOIN user_item_state s
              ON s.user_id = :user_id AND s.library_id = t.library_id
             AND s.item_key = t.item_key
            LEFT JOIN albums al
              ON al.library_id = t.library_id AND al.item_key = t.album_item_key
            LEFT JOIN artists ar
              ON ar.library_id = t.library_id AND ar.item_key = t.artist_item_key
            WHERE t.library_id = :library_id AND t.section_key = ANY(:sections)
              AND t.item_key = ANY(:tracks)
            """
        ),
        params,
    )
    return list(artists.all()), list(tracks.all())
