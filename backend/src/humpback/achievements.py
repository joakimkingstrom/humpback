"""Achievements: small, silly rewards for milestones, each with a name from music lore.

Each one is a threshold on one of the person's own numbers (library ones count what they
can see). They're worked out when asked for (the app asks every few minutes),
unlocked once, and kept with the date; the app celebrates the ones not seen yet.

The ones about the Humpback network (group `network`) are **the server's**, not a
person's: what it has done with other servers. They're reached once, for everyone on the
server, on the day the server got there (`SERVER_KEY`); each person still gets the
celebration, unless they came to it more than a day later.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, extract, func, select, union
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.instance import _get, _put, get_instance_value, put_instance_value
from humpback.db.models import (
    AgreedClaim,
    Claim,
    GameRound,
    Gig,
    Library,
    LibraryConnection,
    Listen,
    ListenBrainzLink,
    OpenServer,
    Peer,
    PeerGrant,
    ScrobbleTarget,
    Track,
    UserAchievement,
    UserItemState,
)
from humpback.federation import totals
from humpback.history import heard, stats
from humpback.kept import Kept
from humpback.library.queries import long_enough

SETTING_KEY = "achievements"


@dataclass(frozen=True)
class Achievement:
    id: str
    name: str
    group: str  # library | rating | game | gigs | connections | listening | network
    metric: str
    goal: int
    message: str
    hint: str  # what it's for, shown with it


A = Achievement
CATALOGUE: tuple[Achievement, ...] = (
    # The library (what you can see).
    A("roadie", "Roadie", "library", "artists", 100,
      "You carry the gear now. Lift with your knees.", "100 artists in your library"),
    A("session-musician", "Session Musician", "library", "artists", 250,
      "Available for weddings, bar mitzvahs, and your library.", "250 artists in your library"),
    A("headliner", "Headliner", "library", "artists", 500,
      "Your name goes at the top of the poster now.", "500 artists in your library"),
    A("golden-god", "Golden God", "library", "artists", 1000,
      "Shout it from a rooftop in Topeka.", "1,000 artists in your library"),
    A("hall-of-fame", "Hall of Fame", "library", "artists", 2500,
      "Induction speech: keep it under forty minutes.", "2,500 artists in your library"),
    A("deep-cut", "Deep Cut", "library", "tracks", 10_000,
      "Ten thousand tracks. Some of them you've even heard.", "10,000 tracks in your library"),
    A("b-side", "B-Side", "library", "tracks", 25_000,
      "Flip it over. There's more.", "25,000 tracks in your library"),
    A("crate-digger", "Crate Digger", "library", "tracks", 50_000,
      "Your fingertips smell faintly of cardboard sleeves.", "50,000 tracks in your library"),
    A("music-hoarder", "Music Hoarder", "library", "tracks", 100_000,
      "We hope you're not hoarding other things at home as much as you hoard music.",
      "100,000 tracks in your library"),
    A("platinum-record", "Platinum Record", "library", "tracks", 250_000,
      "Frame it. Hang it in the downstairs loo, like the pros.", "250,000 tracks in your library"),
    A("these-go-to-eleven", "These Go to Eleven", "library", "tracks", 1_000_000,
      "Your library has been referred to a support group. They're very understanding. "
      "Please call them.", "1,000,000 tracks in your library"),
    # Rating.
    A("one-hit-wonder", "One-Hit Wonder", "rating", "ratings", 1,
      "Your first rating. A star is born (or half of one).", "Your first rating"),
    A("liner-notes-reader", "Liner Notes Reader", "rating", "rated_tracks", 1000,
      "You've read the small print. All of it.", "1,000 tracks rated"),
    A("air-guitar", "Air Guitar", "rating", "rated_share", 10,
      "A tenth of your tracks rated. Windmill optional.", "10 % of your tracks rated"),
    A("stage-diver", "Stage Diver", "rating", "rated_share", 25,
      "A quarter rated. The crowd caught you. Mostly.", "25 % of your tracks rated"),
    A("encore", "Encore", "rating", "rated_share", 50,
      "Half your tracks rated. They're stamping their feet for more.", "Half your tracks rated"),
    A("critics-choice", "Critic's Choice", "rating", "rated_share", 100,
      "Even the hidden track. Even the 12-minute one.", "Every track rated"),
    # Guess the intro.
    A("sound-check", "Sound Check", "game", "game_rounds", 1,
      "One, two. One, two. Is this thing on?", "Your first round of Guess the intro"),
    A("backstage-pass", "Backstage Pass", "game", "game_rounds", 100,
      "A hundred rounds. Security waves you through now.", "100 rounds of Guess the intro"),
    A("brown-mms", "Brown M&Ms", "game", "game_streak", 10,
      "Every detail of the rider, checked.", "Ten intros right in a row in Guess the intro"),
    # Gigs.
    A("front-row", "Front Row", "gigs", "gigs", 1,
      "Your ears are still ringing. Good.", "Your first gig"),
    A("groupie", "Groupie", "gigs", "gigs", 25,
      "Security knows you by name.", "25 gigs"),
    A("band-aid", "Band-Aid", "gigs", "gigs", 50,
      "Not a groupie. You're here for the music, obviously.", "50 gigs"),
    A("tour-bus", "Tour Bus", "gigs", "venues", 10,
      "Ten venues. You know where every one keeps its toilets.", "Gigs at 10 different venues"),
    A("world-tour", "World Tour", "gigs", "countries", 3,
      "Three countries. Your passport has a merch stand.", "Gigs in 3 countries"),
    A("residency", "Residency", "gigs", "gigs_in_a_year", 12,
      "A gig a month for a year. Vegas has been in touch.", "12 gigs in one year"),
    # Connections.
    A("patch-bay", "Patch Bay", "connections", "scrobble_services", 1,
      "Plugged in. Every play counted.", "A scrobble service connected"),
    A("daisy-chain", "Daisy Chain", "connections", "scrobble_services", 3,
      "Three services, one cable. What could go wrong?", "3 scrobble services connected"),
    # The Humpback network: the server's own, for everyone on it (`server_metrics`).
    A("first-contact", "First Contact", "network", "network_servers", 1,
      "Somebody's out there. They like music too.", "A server of humpback.network met"),
    A("support-slot", "Support Slot", "network", "network_servers", 10,
      "Ten servers know your name. Second on the bill.", "10 servers of humpback.network met"),
    A("festival-bill", "Festival Bill", "network", "network_servers", 100,
      "A hundred servers. Your name's in the small print, but it's on the poster.",
      "100 servers of humpback.network met"),
    A("liner-notes", "Liner Notes", "network", "network_given", 1_000,
      "A thousand answers passed along. Somebody read the small print.",
      "1,000 answers from the sources given to other servers"),
    A("the-archivist", "The Archivist", "network", "network_given", 100_000,
      "A hundred thousand answers given. The library of Alexandria, with better drummers.",
      "100,000 answers from the sources given to other servers"),
    A("borrowed-chords", "Borrowed Chords", "network", "network_saved", 100,
      "A hundred things you didn't have to look up. Somebody else knew the song.",
      "100 answers had from other servers, with no source asked"),
    A("standing-on-shoulders", "Standing on Shoulders", "network", "network_saved", 10_000,
      "Ten thousand lookups a source never had to answer. It says thanks.",
      "10,000 answers had from other servers, with no source asked"),
    A("duet", "Duet", "network", "paired_servers", 1,
      "Two servers, one song. Don't fight over the harmony.", "Paired with another server"),
    A("supergroup", "Supergroup", "network", "paired_servers", 5,
      "Five servers in one band. Somebody's going to want a solo album.", "Paired with 5 servers"),
    A("big-band", "Big Band", "network", "paired_servers", 10,
      "Ten servers. You'll need a bigger stage, and a conductor.", "Paired with 10 servers"),
    A("mixtape-for-a-friend", "Mixtape for a Friend", "network", "network_sent_mb", 1_000,
      "A gigabyte of music played from your library by friends. Side B is the good one.",
      "1 GB of music played from this library by people at paired servers"),
    A("pirate-radio", "Pirate Radio", "network", "network_sent_mb", 100_000,
      "A hundred gigabytes on air for your friends. No licence, no adverts, no playlist meetings.",
      "100 GB of music played from this library by people at paired servers"),
    A("borrowed-records", "Borrowed Records", "network", "network_played", 100,
      "A hundred tracks played from friends' libraries. Do give them back.",
      "100 tracks played from libraries paired servers share with people here"),
    A("house-guest", "House Guest", "network", "network_played", 5_000,
      "Five thousand tracks from friends' shelves. You know where they keep the good stuff.",
      "5,000 tracks played from libraries paired servers share with people here"),
    # Listening.
    A("heavy-rotation", "Heavy Rotation", "listening", "scrobbles", 10_000,
      "Ten thousand scrobbles. The needle's worn a groove.", "10,000 scrobbles"),
    A("gold-record", "Gold Record", "listening", "scrobbles", 100_000,
      "A hundred thousand scrobbles. Your neighbours have opinions.", "100,000 scrobbles"),
    A("on-tour", "On Tour", "listening", "streak", 30,
      "Thirty days in a row. No days off on this tour.", "Listening 30 days in a row"),
    A("deep-diver", "Deep Diver", "listening", "artists_heard", 1000,
      "A thousand artists heard. Somewhere, a record shop clerk weeps with pride.",
      "1,000 different artists heard"),
    # Heard so far: the share of your library's songs you've played.
    A("needle-drop", "Needle Drop", "listening", "heard_share", 5,
      "Five per cent heard. The needle's down; the rest is just patience.",
      "5 % of your library heard"),
    A("opening-act", "Opening Act", "listening", "heard_share", 10,
      "A tenth heard. Nobody's here yet, but you're warmed up.", "10 % of your library heard"),
    A("side-a", "Side A", "listening", "heard_share", 25,
      "A quarter heard. Time to flip the record.", "25 % of your library heard"),
    A("greatest-hits", "Greatest Hits", "listening", "heard_share", 50,
      "Half your library heard. The other half is all deep cuts now.",
      "Half your library heard"),
    A("box-set", "Box Set", "listening", "heard_share", 75,
      "Three quarters heard. You've reached the disc of rarities and demos.",
      "75 % of your library heard"),
    A("completist", "Completist", "listening", "heard_share", 100,
      "Every song in your library, heard. Even the 40-minute hidden track. Even twice.",
      "Your whole library heard"),
)  # fmt: skip


async def enabled_for_everyone(db: AsyncSession) -> bool:
    return bool((await _get(db, SETTING_KEY) or {}).get("enabled", True))


async def set_enabled_for_everyone(db: AsyncSession, enabled: bool) -> None:
    await _put(db, SETTING_KEY, {"enabled": enabled})


# The numbers are a dozen counts over everything a person has (their library, their ratings,
# their whole listening history), asked for by every open tab while the app is open. They
# move slowly, so each person's are kept an hour, in each process: an achievement reached
# is unlocked, and celebrated, within the hour.
_numbers: Kept[dict[str, int]] = Kept(keep_for=3600.0)


async def counted(db: AsyncSession, user_id: int) -> Any:
    """Which of a person's items their numbers count. With a library of Humpback's own,
    only that one: what came over from Plex is there too, and counting both libraries
    counts every rating twice (it showed 17,000 ratings for 9,400 rated tracks)."""
    own = await db.scalar(
        select(LibraryConnection.library_id)
        .join(Library, Library.id == LibraryConnection.library_id)
        .where(LibraryConnection.user_id == user_id, Library.kind == "own")
        .limit(1)
    )
    mine = UserItemState.user_id == user_id
    return mine if own is None else and_(mine, UserItemState.library_id == own)


async def rated(db: AsyncSession, user_id: int) -> dict[str, int]:
    """How many tracks, albums and artists a person has rated (a rating of none isn't one)."""
    rows = await db.execute(
        select(UserItemState.item_type, func.count())
        .where(await counted(db, user_id), UserItemState.user_rating > 0)
        .group_by(UserItemState.item_type)
    )
    return {kind: count for kind, count in rows.all()}


async def metrics(db: AsyncSession, user_id: int, tz: ZoneInfo | None = None) -> dict[str, int]:
    """The numbers achievements are about, for one person."""
    out: dict[str, int] = {}
    long = long_enough()
    rows = await db.execute(
        select(
            UserItemState.item_type,
            func.count(),
            func.count().filter(UserItemState.user_rating > 0),
            # (The share of tracks rated leaves out the short ones, as Rate does.)
            func.count().filter(long),
            func.count().filter(long, UserItemState.user_rating > 0),
        )
        .outerjoin(
            Track,
            and_(
                Track.library_id == UserItemState.library_id,
                Track.item_key == UserItemState.item_key,
            ),
        )
        .where(await counted(db, user_id))
        .group_by(UserItemState.item_type)
    )
    ratings = tracks = rated_tracks = 0
    for kind, count, rated, of_long, rated_long in rows.all():
        out[f"{kind}s"] = count
        ratings += rated
        if kind == "track":
            out["rated_tracks"] = rated
            tracks, rated_tracks = of_long, rated_long
    out["ratings"] = ratings
    # Whole per cent, rounded down; 100 only when every song is rated.
    out["rated_share"] = (
        100
        if tracks and rated_tracks >= tracks
        else (100 * rated_tracks // tracks if tracks else 0)
    )

    game = (
        await db.execute(
            select(func.count(), func.coalesce(func.max(GameRound.streak), 0)).where(
                GameRound.user_id == user_id
            )
        )
    ).one()
    out["game_rounds"], out["game_streak"] = int(game[0]), int(game[1])

    gigs = (
        await db.execute(
            select(
                func.count(),
                func.count(func.distinct(func.lower(Gig.venue))),
                func.count(func.distinct(Gig.country)),
            ).where(Gig.user_id == user_id)
        )
    ).one()
    out["gigs"], out["venues"], out["countries"] = int(gigs[0]), int(gigs[1]), int(gigs[2])
    year = extract("year", Gig.date)
    out["gigs_in_a_year"] = int(
        await db.scalar(
            select(func.count())
            .where(Gig.user_id == user_id)
            .group_by(year)
            .order_by(func.count().desc())
            .limit(1)
        )
        or 0
    )

    services = await db.scalar(select(func.count()).where(ScrobbleTarget.user_id == user_id)) or 0
    services += 1 if await db.get(ListenBrainzLink, user_id) else 0
    out["scrobble_services"] = services

    listens = (
        await db.execute(
            select(func.count(), func.count(func.distinct(Listen.artist_key))).where(
                Listen.user_id == user_id, Listen.duplicate_of.is_(None)
            )
        )
    ).one()
    out["scrobbles"], out["artists_heard"] = int(listens[0]), int(listens[1])
    out["heard_share"] = heard.share(*await heard.heard_so_far(db, user_id))
    zone = tz or ZoneInfo("UTC")
    days = await stats.listening_days(db, user_id, zone)
    out["streak"] = stats.streaks(days, dt.datetime.now(zone).date())[1] if days else 0
    return out


SERVER_KEY = "achievements.server"  # {achievement: when the server reached it}
NEWS_FOR = dt.timedelta(days=1)  # how long a server's achievement is celebrated by its people


async def server_metrics(db: AsyncSession) -> dict[str, int]:
    """The server's own numbers: what it has done with other servers. The same for
    everyone on it. Paired servers are those paired now; what was reached stays reached."""
    held_elsewhere = union(
        select(Claim.key).where(Claim.peer_id.is_not(None)), select(AgreedClaim.key)
    ).subquery()
    own = select(Claim.id).where(Claim.peer_id.is_(None), Claim.key == held_elsewhere.c.key)
    kept = await totals.get(db)
    return {
        "network_servers": int(await db.scalar(select(func.count()).select_from(OpenServer)) or 0),
        "network_given": kept.get(totals.GIVEN, 0),
        "network_played": kept.get(totals.PLAYED, 0),
        # Answers on hand that came from other servers, for things no source was asked about.
        "network_saved": int(
            await db.scalar(select(func.count()).select_from(held_elsewhere).where(~own.exists()))
            or 0
        ),
        "paired_servers": int(await db.scalar(select(func.count()).select_from(Peer)) or 0),
        "network_sent_mb": int(
            (await db.scalar(select(func.coalesce(func.sum(PeerGrant.bytes_sent), 0))) or 0)
            // 1_000_000
        ),
    }


_SERVERS = frozenset(a.id for a in CATALOGUE if a.group == "network")


async def _server_reached(
    db: AsyncSession, numbers: dict[str, int], now: dt.datetime
) -> dict[str, dt.datetime]:
    """When the server reached each of its achievements; ones just reached are kept, with
    now. The caller commits."""
    kept = await get_instance_value(db, SERVER_KEY)
    reached: dict[str, dt.datetime] = {}
    if isinstance(kept, dict):
        for name, when in kept.items():
            try:
                reached[str(name)] = dt.datetime.fromisoformat(str(when))
            except ValueError:
                continue
    new = [
        a.id
        for a in CATALOGUE
        if a.id in _SERVERS and a.id not in reached and numbers.get(a.metric, 0) >= a.goal
    ]
    if new:
        reached.update(dict.fromkeys(new, now))
        await put_instance_value(
            db, SERVER_KEY, {name: when.isoformat() for name, when in reached.items()}
        )
    return reached


@dataclass
class Progress:
    achievement: Achievement
    value: int
    unlocked_at: dt.datetime | None
    seen: bool


async def evaluate(db: AsyncSession, user_id: int, tz: ZoneInfo | None = None) -> list[Progress]:
    """Every achievement with the person's progress; newly reached ones are unlocked (and
    stay unlocked even if a number later goes down). The numbers are worked out once an hour
    (see `_numbers`); what's unlocked and what's been celebrated is always as it is now."""
    key = (user_id, str(tz) if tz else "UTC")
    known = _numbers.get(key)
    if known is not None:
        numbers = known
    else:
        numbers = _numbers.put(key, await metrics(db, user_id, tz) | await server_metrics(db))
    now = dt.datetime.now(dt.UTC)
    # (Numbers from before unlocked what they reach when they were worked out.)
    if known is None:
        servers = await _server_reached(db, numbers, now)
        reached = [
            a.id for a in CATALOGUE if a.id not in _SERVERS and numbers.get(a.metric, 0) >= a.goal
        ]
        rows = [
            {"user_id": user_id, "achievement": i, "unlocked_at": now, "seen_at": None}
            for i in reached
        ]
        # The server's: on the day it got there. Old news isn't celebrated by someone who
        # comes to it later.
        rows += [
            {"user_id": user_id, "achievement": i, "unlocked_at": when,
             "seen_at": now if now - when > NEWS_FOR else None}
            for i, when in servers.items()
            if i in _SERVERS
        ]  # fmt: skip
        if rows:
            await db.execute(
                insert(UserAchievement)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["user_id", "achievement"])
            )
        await db.commit()
    unlocked = {
        a.achievement: a
        for a in await db.scalars(select(UserAchievement).where(UserAchievement.user_id == user_id))
    }
    return [
        Progress(
            a,
            numbers.get(a.metric, 0),
            unlocked[a.id].unlocked_at if a.id in unlocked else None,
            a.id in unlocked and unlocked[a.id].seen_at is not None,
        )
        for a in CATALOGUE
    ]


async def mark_seen(db: AsyncSession, user_id: int, ids: list[str]) -> None:
    rows = await db.scalars(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement.in_(ids),
            UserAchievement.seen_at.is_(None),
        )
    )
    now = dt.datetime.now(dt.UTC)
    for row in rows:
        row.seen_at = now
    await db.commit()
