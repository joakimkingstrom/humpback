"""My library: the part of the server's library a person has made their own.

What's in it is a rule, never a list: everything but some artists, or only what was chosen
(broad genres, artists, and how far to stray from them), so new music that fits joins by
itself. An artist added or left out by hand always wins.

- A genre is all of its artists, until artists are chosen in it: then it's what's around
  them.
- A degree is a step from an artist to those who sound most like them (`sonic_neighbours`):
  one degree is the artists the chosen ones sound like, two the artists those sound like.
- An artist can be left out alone, or with those who sound a lot like them (each among the
  other's nearest few), whoever arrives later too: but not one who's nearer an artist chosen.

What the rule comes to is kept (`my_library_artists`), so lists only look it up
(humpback.library.queries.visible, `mine`). It's worked out again when the rule changes, when
the folder has been read, and when who sounds like whom has been worked out again. Friends'
music is never part of it, and playlists, ratings, and the history never change with it.
"""

from __future__ import annotations

import random
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import (
    Artist,
    LibraryConnection,
    MyLibrary,
    MyLibraryArtist,
    SonicNeighbour,
    SoniversePoint,
)
from humpback.federation import shared

MOST_DEGREES = 6
# A step goes to this many of an artist's nearest.
STEP = 8
# Two artists sound a lot alike when each is among the other's this many nearest.
ALIKE = 10

Genre = Literal[
    "rock",
    "metal",
    "pop",
    "electronic",
    "hiphop",
    "funk",
    "jazz",
    "classical",
    "folk",
    "blues",
    "reggae",
    "soundtracks",
    "other",
]
Why = Literal["everything", "chosen", "genre", "added", "near", "left_out", "alike", "far"]

# Styles (Discogs') that make a genre of their own here, or belong to two.
_METAL = {"Crust", "Grindcore", "Goregrind", "Pornogrind", "Deathcore", "Thrash", "Djent"}
_REGGAE = {
    "Dancehall",
    "Dub",
    "Lovers Rock",
    "Ragga",
    "Reggae",
    "Reggae Gospel",
    "Reggae-Pop",
    "Rocksteady",
    "Roots Reggae",
    "Ska",
}
_SOUNDTRACKS = {"Musical", "Score", "Soundtrack", "Theme"}

Keys = Annotated[list[int], Field(max_length=20_000)]


def genres_of(genre: str, style: str | None) -> tuple[Genre, ...]:
    """An artist's genres here, the main one first, from their genre and likeliest style on
    the soniverse: its Rock has Metal in it, and its Other Reggae and Soundtracks. Pop Rock is
    both Pop and Rock, and Blues Rock both Rock and Blues."""
    style = style or ""
    if genre == "rock":
        if "Metal" in style or style in _METAL:
            return ("metal",)
        if style == "Pop Rock":
            return ("rock", "pop")
        return ("rock", "blues") if style == "Blues Rock" else ("rock",)
    if genre == "funk" and "Blues" in style and style != "Rhythm & Blues":
        return ("blues",)
    if genre == "other":
        if style in _REGGAE:
            return ("reggae",)
        return ("soundtracks",) if style in _SOUNDTRACKS else ("other",)
    known: dict[str, Genre] = {
        "pop": "pop",
        "electronic": "electronic",
        "hiphop": "hiphop",
        "funk": "funk",
        "jazz": "jazz",
        "classical": "classical",
        "folk": "folk",
    }
    return (known.get(genre, "other"),)


class ByHand(BaseModel):
    """What's added or left out one by one, by artist key."""

    added: Keys = Field(default_factory=list, description="Always in.")
    left_out: Keys = Field(default_factory=list, description="Left out, only them.")
    left_out_alike: Keys = Field(
        default_factory=list, description="Left out, with those who sound a lot like them."
    )


class ChosenArtist(BaseModel):
    key: int
    genre: Genre | None = Field(
        default=None,
        description="The genre they were chosen in: it's then what's around its chosen "
        "artists, not all of it. None: no genre changes.",
    )


class Chosen(ByHand):
    genres: list[Genre] = Field(default_factory=list, max_length=20)
    artists: list[ChosenArtist] = Field(default_factory=list, max_length=20_000)


class Rule(BaseModel):
    """What's in someone's library. Each way keeps its own choices, so changing between them
    loses nothing."""

    way: Literal["everything", "chosen"] = Field(
        default="chosen",
        description='"everything": all the artists but those left out; "chosen": only what '
        "was chosen, and what's near it.",
    )
    degrees: int = Field(
        default=0,
        ge=0,
        le=MOST_DEGREES,
        description='With "chosen": how many steps from artist to similar artist it goes.',
    )
    everything: ByHand = Field(default_factory=ByHand)
    chosen: Chosen = Field(default_factory=Chosen)


@dataclass(frozen=True)
class Place:
    """Where the rule puts an artist: how many degrees away (None: it never gets there, or
    they're left out), and why (`like`: the left-out artist they sound a lot like)."""

    degree: int | None
    why: Why
    like: int | None = None


@dataclass(frozen=True)
class Sounds:
    """A library's artists as the rule sees them: each one's genres (none when they haven't
    been analysed), and who they sound like, the nearest first."""

    genres: Mapping[int, tuple[Genre, ...]]
    near: Mapping[int, Sequence[int]]

    def alike(self, key: int) -> set[int]:
        """Who sounds a lot like them."""
        return {
            other
            for other in self.near.get(key, ())[:ALIKE]
            if other in self.genres and key in self.near.get(other, ())[:ALIKE]
        }


def _shut(sounds: Sounds, hand: ByHand, chosen: Collection[int]) -> dict[int, Place]:
    """Those left out: by name, or for sounding a lot like one who is (unless an artist
    chosen is nearer to them)."""
    out: dict[int, Place] = {}
    for gone in hand.left_out_alike:
        for key in sounds.alike(gone):
            nearest = sounds.near.get(key, ())
            before = nearest[: nearest.index(gone)] if gone in nearest else ()
            if key not in out and not any(other in chosen for other in before):
                out[key] = Place(None, "alike", gone)
    for key in (*hand.left_out, *hand.left_out_alike):
        out[key] = Place(None, "left_out")
    return out


def _steps(
    sounds: Sounds, start: Iterable[int], shut: Collection[int], most: int
) -> dict[int, int]:
    """How many steps each artist is from those it starts with, never going through one who's
    left out."""
    out = {key: 0 for key in start if key in sounds.genres and key not in shut}
    edge = list(out)
    for step in range(1, most + 1):
        reached = []
        for key in edge:
            for other in sounds.near.get(key, ())[:STEP]:
                if other not in out and other not in shut and other in sounds.genres:
                    out[other] = step
                    reached.append(other)
        edge = reached
    return out


def work_out(rule: Rule, sounds: Sounds) -> dict[int, Place]:
    """Where the rule puts each artist, with every degree up to the most: those in the library
    are the ones with a degree no higher than the rule's."""
    if rule.way == "everything":
        hand: ByHand = rule.everything
        shut = _shut(sounds, hand, ())
        out = {key: shut.get(key, Place(0, "everything")) for key in sounds.genres}
    else:
        hand = rule.chosen
        seeds = {a.key for a in rule.chosen.artists}
        shut = {k: p for k, p in _shut(sounds, hand, seeds).items() if k not in seeds}
        narrowed = {a.genre for a in rule.chosen.artists if a.key in sounds.genres}
        whole = set(rule.chosen.genres) - narrowed
        start = seeds | {key for key, genres in sounds.genres.items() if whole.intersection(genres)}
        away = _steps(sounds, start, shut, MOST_DEGREES)
        out = {}
        for key in sounds.genres:
            if key in shut:
                out[key] = shut[key]
            elif key in seeds:
                out[key] = Place(0, "chosen")
            elif key in away:
                out[key] = Place(away[key], "near" if away[key] else "genre")
            else:
                out[key] = Place(None, "far")
    out.update({key: Place(0, "added") for key in hand.added if key in sounds.genres})
    return out


def within(rule: Rule, places: Mapping[int, Place]) -> set[int]:
    """The artists in the library."""
    return {k for k, p in places.items() if p.degree is not None and p.degree <= rule.degrees}


def reach(rule: Rule, sounds: Sounds, places: Mapping[int, Place], steps: int) -> dict[int, int]:
    """The library's artists (0), and those up to `steps` further that a radio may play."""
    shut = {k for k, p in places.items() if p.why in ("left_out", "alike")}
    return _steps(sounds, within(rule, places), shut, steps)


# --- kept ----------------------------------------------------------------------------------


async def sounds_of(db: AsyncSession, library_id: int) -> Sounds:
    """The server's own artists (never a friend's) as the rule sees them."""
    genres: dict[int, tuple[Genre, ...]] = {}
    rows = await db.execute(
        select(Artist.item_key, SoniversePoint.genre, SoniversePoint.style)
        .outerjoin(
            SoniversePoint,
            (SoniversePoint.library_id == Artist.library_id)
            & (SoniversePoint.artist_item_key == Artist.item_key),
        )
        .where(Artist.library_id == library_id, Artist.section_key.not_in(shared.FRIENDS))
    )
    for key, genre, style in rows:
        genres[key] = genres_of(genre, style) if genre is not None else ()
    near: dict[int, list[int]] = {}
    links = await db.execute(
        select(SonicNeighbour.artist_item_key, SonicNeighbour.neighbour_item_key)
        .where(SonicNeighbour.library_id == library_id)
        .order_by(SonicNeighbour.artist_item_key, SonicNeighbour.rank)
    )
    for key, other in links:
        # (A friend's artist isn't a step to anywhere.)
        if key in genres and other in genres:
            near.setdefault(key, []).append(other)
    return Sounds(genres, near)


async def kept(
    db: AsyncSession, conn: LibraryConnection, *, change: bool = False
) -> MyLibrary | None:
    """Someone's library, if they've made one. `change`: held until the caller commits, so
    changes from two devices follow one another."""
    whose = (conn.user_id, conn.library_id)
    return await db.get(MyLibrary, whose, with_for_update=change, populate_existing=change)


async def refresh(db: AsyncSession, row: MyLibrary, sounds: Sounds | None = None) -> None:
    """Work out what's in someone's library again. The caller commits."""
    sounds = sounds or await sounds_of(db, row.library_id)
    rule = Rule.model_validate(row.rule)
    found = reach(rule, sounds, work_out(rule, sounds), row.radio_degrees or 0)
    whose = (MyLibraryArtist.user_id == row.user_id, MyLibraryArtist.library_id == row.library_id)
    was = dict(
        (
            await db.execute(
                select(MyLibraryArtist.artist_item_key, MyLibraryArtist.beyond).where(*whose)
            )
        ).all()
    )
    gone = [key for key in was if key not in found]
    if gone:
        await db.execute(
            delete(MyLibraryArtist).where(*whose, MyLibraryArtist.artist_item_key.in_(gone))
        )
    changed = [
        {
            "user_id": row.user_id,
            "library_id": row.library_id,
            "artist_item_key": key,
            "beyond": beyond,
        }
        for key, beyond in found.items()
        if was.get(key) != beyond
    ]
    for start in range(0, len(changed), 5000):
        new = insert(MyLibraryArtist).values(changed[start : start + 5000])
        await db.execute(
            new.on_conflict_do_update(
                index_elements=["user_id", "library_id", "artist_item_key"],
                set_={"beyond": new.excluded.beyond},
            )
        )


async def refresh_all(db: AsyncSession, library_id: int) -> int:
    """`refresh` for everyone with a library of their own on this server, when its artists or
    who they sound like may have changed. The caller commits. Returns how many."""
    rows = (
        await db.scalars(
            select(MyLibrary)
            .where(MyLibrary.library_id == library_id)
            .order_by(MyLibrary.user_id)
            .with_for_update()
        )
    ).all()
    if rows:
        sounds = await sounds_of(db, library_id)
        for row in rows:
            await refresh(db, row, sounds)
    return len(rows)


async def save(
    db: AsyncSession, conn: LibraryConnection, rule: Rule, radio_degrees: int | None
) -> MyLibrary:
    """Keep someone's rule (made if they had none), and what it comes to. The caller commits."""
    new = insert(MyLibrary).values(user_id=conn.user_id, library_id=conn.library_id, rule={})
    await db.execute(new.on_conflict_do_nothing())
    row = await kept(db, conn, change=True)
    assert row is not None
    row.rule = rule.model_dump()
    row.radio_degrees = radio_degrees
    conn.my_library_made = True
    await db.flush()
    await refresh(db, row)
    return row


async def show(db: AsyncSession, conn: LibraryConnection, on: bool) -> bool:
    """See only one's own part of the library, or the server's. Friends' libraries are left out
    while it's on, and stay accepted. False when there's none to see. The caller commits."""
    if on and not conn.my_library_made:
        return False
    if on:
        await shared.show(db, conn, False)
    conn.my_library_on = on
    await db.flush()
    return True


async def remove(db: AsyncSession, conn: LibraryConnection) -> None:
    """Forget someone's library: they see the server's again. The caller commits."""
    for model in (MyLibraryArtist, MyLibrary):
        await db.execute(
            delete(model).where(model.user_id == conn.user_id, model.library_id == conn.library_id)
        )
    conn.my_library_on = conn.my_library_made = False
    await db.flush()


async def radio_artists(db: AsyncSession, conn: LibraryConnection) -> set[int] | None:
    """The artists radios and DJs keep to: the person's library, and as much further as they
    let radios stray. None when they see the whole server."""
    if not conn.my_library_on:
        return None
    return set(
        await db.scalars(
            select(MyLibraryArtist.artist_item_key).where(
                MyLibraryArtist.user_id == conn.user_id,
                MyLibraryArtist.library_id == conn.library_id,
            )
        )
    )


Choice = Literal["added", "left_out", "left_out_alike", "none"]


def choose(rule: Rule, key: int, choice: Choice) -> Rule:
    """The rule with an artist added or left out by hand (or neither: "none"), in the way
    it's in now."""
    rule = rule.model_copy(deep=True)
    hand: ByHand = rule.everything if rule.way == "everything" else rule.chosen
    for name in ("added", "left_out", "left_out_alike"):
        setattr(hand, name, [k for k in getattr(hand, name) if k != key])
    if choice != "none":
        getattr(hand, choice).append(key)
    if choice.startswith("left_out"):
        rule.chosen.artists = [
            a for a in rule.chosen.artists if a.key != key or rule.way == "everything"
        ]
    return rule


# --- what it sounds like -------------------------------------------------------------------

WINDOW = 2  # a stretch to listen to: this many tens of seconds


def liveliest(energy: str | None, duration_ms: int | None) -> int:
    """Where to start listening to a track, in ms: its most energetic stretch (`energy`: a
    digit for every ten seconds, humpback.sonic_dials.draw), the first of equals. A third in
    when that isn't known."""
    if not energy or len(energy) <= WINDOW:
        return (duration_ms or 0) // 3
    digits = [int(d) for d in energy]
    sums = [sum(digits[i : i + WINDOW]) for i in range(len(digits) - WINDOW + 1)]
    return sums.index(max(sums)) * 10_000


def varied(
    keys: Collection[int], sounds: Sounds, styles: Mapping[int, str | None], rng: random.Random
) -> list[int]:
    """The artists in an order as varied as can be: one of each genre and style first, then
    another of each, and so on; at random within that."""
    order = sorted(keys)
    rng.shuffle(order)
    turns: dict[tuple[object, ...], int] = {}
    placed = []
    for key in order:
        kind = (sounds.genres.get(key, ())[:1], styles.get(key))
        turns[kind] = turns.get(kind, 0) + 1
        placed.append((turns[kind], key))
    return [key for _, key in sorted(placed, key=lambda p: p[0])]
