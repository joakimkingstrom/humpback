"""How popular tracks are, asked of sources that count who listens: ListenBrainz (open data,
but asked with an account's token since it shut scrapers out: Settings → Services → Music).

A source is asked about an artist at a time, for every recording of theirs that's been listened
to. What's kept is a number of listeners for each title, not for each recording: a song is out
in many versions, and listens are spread over them by which one a player happened to match. By
the recording's own ID, ListenBrainz and Last.fm hardly agree on which of the Beatles' songs are
the popular ones; by the title, they do.

A track with no number of its own (from Plex) gets one here, marked in `network_filled` as
ListenBrainz's. It's put on Last.fm's scale, since the two are compared with each other. What the
network or a paired server says goes before it, and it's never said on as this server's own word:
any server can ask for itself.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__, own_library, shared
from humpback.config import Settings
from humpback.db.instance import get_listenbrainz_token
from humpback.db.models import ArtistCount
from humpback.sync.parse import normalise_title
from humpback.sync.places import recompute_places
from humpback.sync.popularity import VARIOUS_ARTISTS_MBID, recompute_popularity

log = logging.getLogger(__name__)

LISTENBRAINZ = "listenbrainz"
USER_AGENT = f"Humpback/{__version__} (self-hosted music library tool)"
INTERVAL = 1.1  # seconds between requests (ListenBrainz asks for one a second at most)
BATCH = 500  # artists a run (about ten minutes)
MOST_TITLES = 3000  # kept of an artist's, the most listened to first
MAX_ERRORS = 3  # in a row, before a run stops
# How often an artist is asked about again: one with something new out is still finding its
# listeners, the others' numbers hardly move.
NEW_FOR = dt.timedelta(days=365)
NEW_EVERY = dt.timedelta(days=7)
OTHERS_EVERY = dt.timedelta(days=60)
# Last.fm's listeners for each of ListenBrainz's (measured on eight well-known artists: 4.8 to
# 6.1 for tracks with over 4,000 there).
SCALE = 5


class SourceError(Exception):
    """The source couldn't be reached, or its answer couldn't be read."""


class TokenRefused(SourceError):
    """The source doesn't take the token."""


def by_title(recordings: Any) -> dict[str, int]:
    """Title → listeners, by the version most listen to; the most listened to first."""
    if not isinstance(recordings, list):
        raise SourceError("not a list of recordings")
    out: dict[str, int] = {}
    for r in recordings:
        if not isinstance(r, dict):
            continue
        name, listeners = r.get("recording_name"), r.get("total_user_count")
        if not isinstance(name, str) or not isinstance(listeners, int) or listeners <= 0:
            continue
        title = normalise_title(name.replace("\x00", ""))
        if title:
            out[title] = max(out.get(title, 0), listeners)
    return dict(sorted(out.items(), key=lambda s: (-s[1], s[0]))[:MOST_TITLES])


async def ask(http: httpx.AsyncClient, base: str, token: str, artist_mbid: str) -> dict[str, int]:
    """An artist's titles and their listeners on ListenBrainz (none: it doesn't know the
    artist). Asks once more when it's busy or the answer can't be read."""
    problem = ""
    for attempt in range(2):
        await shared.gate("listenbrainz-popularity", INTERVAL)
        try:
            got = await http.get(
                f"{base.rstrip('/')}/1/popularity/top-recordings-for-artist/{artist_mbid}",
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                    "Authorization": f"Token {token}",
                },
                timeout=60,
            )
        except httpx.HTTPError as exc:
            problem = f"can't be reached: {type(exc).__name__}"
            continue
        if got.status_code in (400, 404):
            return {}
        if got.status_code in (401, 403):
            raise TokenRefused("ListenBrainz doesn't accept the token")
        if got.status_code == 429 and attempt == 0:
            wait = got.headers.get("X-RateLimit-Reset-In", "")
            await asyncio.sleep(min(60, int(wait)) if wait.isdigit() else 10)
        if got.status_code != 200:
            problem = f"answered {got.status_code}"
            continue
        try:
            # (Megabytes for the best known: read beside the event loop.)
            return await asyncio.to_thread(lambda body: by_title(json.loads(body)), got.content)
        except ValueError, SourceError:
            problem = "gave an answer that couldn't be read"
    raise SourceError(f"ListenBrainz {problem}")


_DUE = text(
    """
    SELECT a.mbid
    FROM (
        SELECT DISTINCT mbid FROM artists
        WHERE library_id = :library_id AND mbid <> :various
          AND mbid ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    ) a
    LEFT JOIN artist_counts c ON c.artist_mbid = a.mbid AND c.source = :source
    WHERE c.checked_at IS NULL
       OR c.checked_at < :now - CASE WHEN EXISTS (
              SELECT 1 FROM release_groups rg
              WHERE rg.artist_mbid = a.mbid AND rg.kind IN ('album', 'ep', 'single')
                AND rg.released BETWEEN CAST(:new_since AS date) AND CAST(:now AS date)
          ) THEN CAST(:new_every AS interval) ELSE CAST(:others_every AS interval) END
    ORDER BY c.checked_at NULLS FIRST, a.mbid
    LIMIT :limit
    """
)


async def due(db: AsyncSession, library_id: int, now: dt.datetime, limit: int = BATCH) -> list[str]:
    """The artists to ask about: those never asked about first."""
    rows = await db.scalars(
        _DUE,
        {
            "library_id": library_id,
            "various": VARIOUS_ARTISTS_MBID,
            "source": LISTENBRAINZ,
            "now": now,
            "new_since": now - NEW_FOR,
            "new_every": NEW_EVERY,
            "others_every": OTHERS_EVERY,
            "limit": limit,
        },
    )
    return [str(m) for m in rows]


async def keep(db: AsyncSession, artist_mbid: str, titles: dict[str, int]) -> None:
    row = insert(ArtistCount).values(
        artist_mbid=artist_mbid,
        source=LISTENBRAINZ,
        titles=titles,
        checked_at=dt.datetime.now(dt.UTC),
    )
    await db.execute(
        row.on_conflict_do_update(
            index_elements=["artist_mbid", "source"],
            set_={"titles": row.excluded.titles, "checked_at": row.excluded.checked_at},
        )
    )


# The tracks with no number, and those with ListenBrainz's by the artists just asked about, each
# with the artist its title is looked for under: the album's, unless the track is by somebody
# else the library has too (on a compilation, or a split).
_FILL = text(
    """
    WITH open AS MATERIALIZED (
        SELECT t.item_key, t.title_norm, t.popularity,
               CASE WHEN a.mbid <> :various AND (
                        t.artist_key IS NULL OR t.artist_key = a.name_key
                        OR (a.name_key <> '' AND (starts_with(t.artist_key, a.name_key || ' ')
                                                  OR starts_with(t.artist_key, a.name_key || ','))))
                    THEN a.mbid
                    ELSE coalesce(other.mbid, nullif(a.mbid, :various)) END AS mbid,
               f.item_key IS NOT NULL AS ours
        FROM tracks t
        LEFT JOIN artists a ON a.library_id = t.library_id AND a.item_key = t.artist_item_key
        LEFT JOIN (
            SELECT name_key, min(mbid) AS mbid FROM artists
            WHERE library_id = :library_id AND mbid IS NOT NULL AND name_key <> ''
            GROUP BY name_key
        ) other ON other.name_key = split_part(t.artist_key, ' feat. ', 1)
        LEFT JOIN network_filled f
          ON f.library_id = t.library_id AND f.item_key = t.item_key
             AND f.kind = 'popularity' AND f.given_by = :source
        WHERE t.library_id = :library_id AND (t.popularity IS NULL OR f.item_key IS NOT NULL)
    ),
    found AS (
        SELECT o.item_key, CAST(s.value AS bigint) * :scale AS popularity
        FROM artist_counts c
        CROSS JOIN LATERAL jsonb_each_text(c.titles) s
        JOIN open o ON o.mbid = c.artist_mbid AND o.title_norm = s.key
        WHERE c.source = :source
          AND c.artist_mbid IN (
              SELECT mbid FROM open WHERE NOT ours OR mbid = ANY(CAST(:asked AS text[]))
          )
          AND o.popularity IS DISTINCT FROM CAST(s.value AS bigint) * :scale
    ),
    marked AS (
        INSERT INTO network_filled (library_id, item_key, kind, given_by)
        SELECT :library_id, item_key, 'popularity', :source FROM found
        ON CONFLICT (library_id, item_key, kind) DO UPDATE SET given_by = excluded.given_by
    )
    UPDATE tracks t SET popularity = found.popularity
    FROM found
    WHERE t.library_id = :library_id AND t.item_key = found.item_key
    """
)


async def fill(db: AsyncSession, library_id: int, asked: list[str]) -> int:
    """Give the library's tracks with no number ListenBrainz's, and keep up those given it
    before by the artists just asked about; the albums' and artists' follow from their tracks.
    Returns how many tracks changed. The caller commits."""
    done = await db.execute(
        _FILL,
        {
            "library_id": library_id,
            "various": VARIOUS_ARTISTS_MBID,
            "source": LISTENBRAINZ,
            "scale": SCALE,
            "asked": asked,
        },
    )
    changed = max(0, getattr(done, "rowcount", 0) or 0)
    if changed:
        await recompute_popularity(db, library_id)
    elif asked:  # (what else the artists have made says where the library's songs belong)
        await recompute_places(db, library_id)
    return changed


async def look_up(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, limit: int = BATCH
) -> tuple[int, int]:
    """Ask ListenBrainz about the artists it's time for, and fill in the tracks. An artist that
    fails is asked about again next run; a few failures in a row, or a refused token, end this
    one. Returns how many artists were asked about, and how many tracks changed."""
    own = await own_library.find(db)
    token, _ = await get_listenbrainz_token(db, settings)
    if own is None or token is None:
        return 0, 0
    library_id = own.id
    asked: list[str] = []
    errors = 0
    for mbid in await due(db, library_id, dt.datetime.now(dt.UTC), limit):
        await db.commit()  # (no transaction held open while waiting for an answer)
        try:
            titles = await ask(http, settings.listenbrainz_api_url, token, mbid)
        except TokenRefused as exc:
            log.warning("%s: set another under Settings → Services → Music", exc)
            break
        except SourceError as exc:
            errors += 1
            log.info("popularity of %s: %s", mbid, exc)
            if errors >= MAX_ERRORS:
                break
            continue
        errors = 0
        await keep(db, mbid, titles)
        asked.append(mbid)
    await db.commit()
    changed = await fill(db, library_id, asked)
    await db.commit()
    return len(asked), changed
