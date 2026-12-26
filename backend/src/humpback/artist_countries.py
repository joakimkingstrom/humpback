"""Where artists are from: the library's country tag (brought over from Plex), else MusicBrainz
(looked up by the worker and kept in `artist_areas`). The worker goes at half MusicBrainz's
pace, one artist every two seconds, leaving room for the web app's own MusicBrainz requests (the
tag editor's)."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Iterable
from dataclasses import dataclass

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.countries import country_code
from humpback.db.models import Artist, ArtistArea, ItemTag, Tag

log = logging.getLogger(__name__)

# How long "not found" is believed before looking again.
RETRY_AFTER = dt.timedelta(days=90)
# Artists looked up per run (about ten minutes at one every two seconds).
BATCH = 300
PAUSE = 1.0  # seconds, on top of MusicBrainz's own one-a-second spacing
VARIOUS = {"various artists", "various", "va"}


@dataclass(frozen=True)
class ArtistKey:
    item_key: int
    title: str
    mbid: str | None
    name_key: str | None

    @property
    def area_key(self) -> str | None:
        if self.mbid and musicbrainz.MBID.fullmatch(self.mbid):
            return f"mbid:{self.mbid}"
        if self.name_key:
            return f"name:{self.name_key}"
        return None


async def plex_countries(
    db: AsyncSession, library_id: int, item_keys: list[int] | None = None
) -> dict[int, str]:
    """Artists' countries from the library's country tags (the first one Humpback knows): every
    artist's, or just these ones'."""
    query = (
        select(ItemTag.item_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(ItemTag.library_id == library_id, Tag.kind == "country")
        .order_by(ItemTag.item_key, Tag.name)
    )
    if item_keys is not None:
        query = query.where(ItemTag.item_key.in_(item_keys))
    rows = await db.execute(query)
    out: dict[int, str] = {}
    for key, name in rows.all():
        if key not in out and (code := country_code(name)):
            out[key] = code
    return out


async def artist_country(db: AsyncSession, library_id: int, artist: ArtistKey) -> str | None:
    """One artist's country (ISO code): the library's, else MusicBrainz's (None: not known yet)."""
    names = await db.scalars(
        select(Tag.name)
        .join(ItemTag, ItemTag.tag_id == Tag.id)
        .where(
            ItemTag.library_id == library_id,
            ItemTag.item_key == artist.item_key,
            Tag.kind == "country",
        )
        .order_by(Tag.name)
    )
    for name in names:
        if plex := country_code(name):
            return plex
    if artist.area_key is None:
        return None
    found: str | None = await db.scalar(
        select(ArtistArea.country_code).where(ArtistArea.key == artist.area_key)
    )
    return found


async def countries_for(
    db: AsyncSession, library_id: int, artists: Iterable[ArtistKey]
) -> tuple[dict[int, str], int]:
    """Each artist's country (the library's, else MusicBrainz's), and how many are still waiting
    for a MusicBrainz lookup."""
    artists = list(artists)
    plex = await plex_countries(db, library_id)
    keys = {a.area_key for a in artists if a.item_key not in plex and a.area_key}
    areas: dict[str, str | None] = {}
    key_list = list(keys)
    for start in range(0, len(key_list), 5000):
        chunk = key_list[start : start + 5000]
        rows = await db.execute(
            select(ArtistArea.key, ArtistArea.country_code).where(ArtistArea.key.in_(chunk))
        )
        areas.update(dict(rows.all()))
    out: dict[int, str] = {}
    pending = 0
    for a in artists:
        if a.item_key in plex:
            out[a.item_key] = plex[a.item_key]
        elif a.area_key in areas:
            if (code := areas[a.area_key]) is not None:
                out[a.item_key] = code
        elif a.area_key and a.title.strip().casefold() not in VARIOUS:
            pending += 1
    return out, pending


async def countries_of(
    db: AsyncSession, library_id: int, item_keys: Iterable[int]
) -> dict[int, str]:
    """Some artists' countries (the library's, else MusicBrainz's), by item key: for a page of
    tracks, without reading every artist's."""
    keys = list(set(item_keys))
    if not keys:
        return {}
    out = await plex_countries(db, library_id, keys)
    rest = [key for key in keys if key not in out]
    if not rest:
        return out
    artists = [
        ArtistKey(*row)
        for row in await db.execute(
            select(Artist.item_key, Artist.title, Artist.mbid, Artist.name_key).where(
                Artist.library_id == library_id, Artist.item_key.in_(rest)
            )
        )
    ]
    areas = {a.area_key for a in artists if a.area_key}
    if not areas:
        return out
    codes: dict[str, str] = {
        key: code
        for key, code in await db.execute(
            select(ArtistArea.key, ArtistArea.country_code).where(ArtistArea.key.in_(areas))
        )
        if code
    }
    for a in artists:
        if a.area_key in codes:
            out[a.item_key] = codes[a.area_key]
    return out


async def to_look_up(db: AsyncSession, now: dt.datetime, limit: int = BATCH) -> list[ArtistKey]:
    """Artists (on any server) with no country in the library, not looked up yet (or not found
    a while ago); those with a MusicBrainz ID first."""
    has_country = (
        select(ItemTag.item_key)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(
            ItemTag.library_id == Artist.library_id,
            ItemTag.item_key == Artist.item_key,
            Tag.kind == "country",
        )
        .exists()
    )
    rows = await db.execute(
        select(Artist.item_key, Artist.title, Artist.mbid, Artist.name_key)
        .where(~has_country)
        .order_by(Artist.mbid.is_(None), Artist.library_id, Artist.item_key)
    )
    candidates: dict[str, ArtistKey] = {}
    for key, title, mbid, name_key in rows.all():
        artist = ArtistKey(key, title, mbid, name_key)
        if artist.area_key and title.strip().casefold() not in VARIOUS:
            candidates.setdefault(artist.area_key, artist)
    if not candidates:
        return []
    known: set[str] = set()
    key_list = list(candidates)
    for start in range(0, len(key_list), 5000):
        chunk = key_list[start : start + 5000]
        known.update(
            await db.scalars(
                select(ArtistArea.key).where(
                    ArtistArea.key.in_(chunk),
                    or_(
                        ArtistArea.country_code.is_not(None),
                        and_(
                            ArtistArea.country_code.is_(None),
                            ArtistArea.checked_at > now - RETRY_AFTER,
                        ),
                    ),
                )
            )
        )
    return [a for k, a in candidates.items() if k not in known][:limit]


async def look_up(db: AsyncSession, http: httpx.AsyncClient, limit: int = BATCH) -> int:
    """Look up artists' countries on MusicBrainz; returns how many were
    looked up. Stops early when MusicBrainz is unreachable or busy (tried next run)."""
    now = dt.datetime.now(dt.UTC)
    done = 0
    for artist in await to_look_up(db, now, limit):
        if done:
            await asyncio.sleep(PAUSE)
        try:
            if artist.mbid and artist.area_key and artist.area_key.startswith("mbid:"):
                code = await musicbrainz.artist_country(http, artist.mbid)
            else:
                code = await musicbrainz.find_artist_country(http, artist.title)
        except musicbrainz.NotFound:
            code = None
        except musicbrainz.MusicBrainzError as exc:
            log.info("MusicBrainz artist lookups paused: %s", exc)
            break
        stmt = insert(ArtistArea).values(
            key=artist.area_key, country_code=code, checked_at=dt.datetime.now(dt.UTC)
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["key"],
                set_={
                    "country_code": stmt.excluded.country_code,
                    "checked_at": stmt.excluded.checked_at,
                    "peer_id": None,  # this server's own answer now
                },
            )
        )
        await db.commit()
        done += 1
    return done
