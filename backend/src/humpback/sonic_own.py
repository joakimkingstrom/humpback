"""Dials of the owner's own making, beside soft-to-heavy and calm-to-energetic.

A dial is two ends with names ("dark" and "bright"). It's taught the way the other two are,
by rounds asking which of two tracks is more so (humpback.sonic_rounds), and placed the
same way, every analysed track from -1 to 1 by rank (humpback.sonic_dials; kept in
`track_analyses.own`, by the dial's slug).

It can be started off from examples: a few artists that stand for each end. Some of their
analysed tracks are kept as the dial's examples, and count as answers nobody gave ("each of
these is more so than each of those"). That makes a first guess at once, before any round;
real answers then teach it properly, and say how good it is.

Three come ready-made with every library (PRESETS): dark to bright, acoustic to electronic,
sad to happy. They're dials like the owner's own, with slugs that stay the same everywhere,
start from the words at their ends, can't be taken away, and don't count towards MOST.
"""

from __future__ import annotations

import secrets

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import SonicHeavierRound, SonicOwnDial, Track, TrackAnalysis

# The dials every library has beside soft-to-heavy and calm-to-energetic: slug → its two ends.
PRESETS: dict[str, tuple[str, str]] = {
    "bright": ("Dark", "Bright"),
    "electronic": ("Acoustic", "Electronic"),
    "happy": ("Sad", "Happy"),
}
# The most dials a server has (what they're used in has to stay usable).
MOST = 8
# The most tracks that stand for one end (each pairs with each of the other end's).
EXAMPLES = 8
ARTISTS = 10


class TooMany(Exception):
    """The server has all the dials it can have."""


class Preset(Exception):
    """The dial is one every library has: it stays."""


async def _examples(db: AsyncSession, library_id: int, artists: list[int]) -> list[str]:
    """Up to EXAMPLES of these artists' analysed tracks, an artist at a time in turn so each
    has its say, and the same ones every time."""
    if not artists:
        return []
    rows = await db.execute(
        select(Track.artist_item_key, TrackAnalysis.audio_id)
        .join(
            TrackAnalysis,
            (TrackAnalysis.library_id == Track.library_id)
            & (TrackAnalysis.item_key == Track.item_key),
        )
        .where(Track.library_id == library_id, Track.artist_item_key.in_(artists))
        .group_by(Track.artist_item_key, TrackAnalysis.audio_id)
        .order_by(func.md5(TrackAnalysis.audio_id))
    )
    by_artist: dict[int, list[str]] = {}
    for artist, audio in rows:
        if artist is not None:
            by_artist.setdefault(artist, []).append(audio)
    out: list[str] = []
    turn = 0
    while len(out) < EXAMPLES and any(len(v) > turn for v in by_artist.values()):
        for artist in artists:
            tracks = by_artist.get(artist, [])
            if len(tracks) > turn and len(out) < EXAMPLES and tracks[turn] not in out:
                out.append(tracks[turn])
        turn += 1
    return out


async def _presets(db: AsyncSession, library_id: int) -> None:
    """See that the library has the ready-made dials (it gets them the first time anything
    asks for its dials)."""
    made = await db.execute(
        insert(SonicOwnDial)
        .values(
            [
                {
                    "library_id": library_id,
                    "slug": slug,
                    "low": low,
                    "high": high,
                    "low_artists": [],
                    "high_artists": [],
                    "low_examples": [],
                    "high_examples": [],
                    "state": {},
                }
                for slug, (low, high) in PRESETS.items()
            ]
        )
        .on_conflict_do_nothing(index_elements=["library_id", "slug"])
        .returning(SonicOwnDial.id)
    )
    if made.all():
        await db.commit()


async def dials(db: AsyncSession, library_id: int) -> list[SonicOwnDial]:
    """The library's dials beside the two fixed ones: the ready-made ones first, then the
    owner's own."""
    await _presets(db, library_id)
    return list(
        await db.scalars(
            select(SonicOwnDial)
            .where(SonicOwnDial.library_id == library_id)
            .order_by(SonicOwnDial.slug.not_in(PRESETS), SonicOwnDial.id)
        )
    )


async def find(db: AsyncSession, library_id: int, slug: str) -> SonicOwnDial | None:
    found: SonicOwnDial | None = await db.scalar(
        select(SonicOwnDial).where(SonicOwnDial.library_id == library_id, SonicOwnDial.slug == slug)
    )
    return found


async def create(
    db: AsyncSession,
    library_id: int,
    user_id: int,
    low: str,
    high: str,
    low_artists: list[int],
    high_artists: list[int],
) -> SonicOwnDial:
    """A new dial. Examples only count when both ends have some (one end alone says nothing
    about which way the dial runs). Raises TooMany."""
    if len([d for d in await dials(db, library_id) if d.slug not in PRESETS]) >= MOST:
        raise TooMany
    low_examples = await _examples(db, library_id, low_artists[:ARTISTS])
    high_examples = await _examples(db, library_id, high_artists[:ARTISTS])
    shared = set(low_examples) & set(high_examples)
    low_examples = [a for a in low_examples if a not in shared]
    high_examples = [a for a in high_examples if a not in shared]
    if not low_examples or not high_examples:
        low_examples, high_examples = [], []
    dial = SonicOwnDial(
        library_id=library_id,
        slug="d" + secrets.token_hex(4),
        low=low,
        high=high,
        low_artists=low_artists[:ARTISTS],
        high_artists=high_artists[:ARTISTS],
        low_examples=low_examples,
        high_examples=high_examples,
        state={},
        created_by=user_id,
    )
    db.add(dial)
    await db.commit()
    await db.refresh(dial)
    return dial


async def remove(db: AsyncSession, library_id: int, slug: str) -> bool:
    """Take a dial away, with everyone's answers for it and the tracks' places on it.
    Raises Preset for one every library has."""
    if slug in PRESETS:
        raise Preset
    dial = await find(db, library_id, slug)
    if dial is None:
        return False
    await db.execute(
        delete(SonicHeavierRound).where(
            SonicHeavierRound.library_id == library_id, SonicHeavierRound.dial == slug
        )
    )
    await db.execute(
        text(
            "UPDATE track_analyses SET own = own - CAST(:slug AS text)"
            " WHERE library_id = :library_id AND own ? CAST(:slug AS text)"
        ),
        {"library_id": library_id, "slug": slug},
    )
    await db.delete(dial)
    await db.commit()
    return True
