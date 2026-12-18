"""Is it there? Rounds that check what the analysis hears, stretch by stretch."""

from __future__ import annotations

import random

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import sonic_hear, sonic_instruments
from humpback.db import get_sessionmaker
from humpback.db.models import (
    Library,
    SonicHearRound,
    Track,
    TrackAnalysis,
    TrackInstrument,
    User,
)
from tests.fakes import CSRF, FakePlex
from tests.own import connection, owner_with_own_library, signed_in
from tests.test_sync import run_queued_syncs

pytestmark = pytest.mark.db

HAMMOND = "Hammond organ"


def audio(key: int) -> str:
    return f"flac-md5:{key}"


async def analysed() -> int:
    """Five analysed tracks. The analysis hears a Hammond in the second half of 303 and,
    barely, in one stretch of 304; a saxophone all over 301."""
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Library.id))
        assert library_id is not None
        for key in (300, 301, 303, 304, 305):
            db.add(TrackAnalysis(library_id=library_id, item_key=key, audio_id=audio(key)))
        heard = {
            (303, HAMMOND): "0000077777",
            (304, HAMMOND): "0000000040",
            (301, "Saxophone"): "9999999999",
        }
        for (key, name), along in heard.items():
            db.add(
                TrackInstrument(
                    library_id=library_id,
                    audio_id=audio(key),
                    name=name,
                    share=0.5,
                    peak=3.0,
                    along=along,
                )
            )
        for track in await db.scalars(select(Track).where(Track.library_id == library_id)):
            track.duration_ms = 100_000
        await db.commit()
        return library_id


async def taught(library_id: int, name: str, answers: list[tuple[int, bool]]) -> None:
    """Answers about an instrument, as if given in rounds: (the analysis's digit, heard)."""
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).order_by(User.id).limit(1))
        assert user_id is not None
        for at, (guess, heard) in enumerate(answers):
            db.add(
                SonicHearRound(
                    user_id=user_id,
                    library_id=library_id,
                    name=name,
                    item_key=900_000 + at,
                    audio_id=f"taught:{at}",
                    at=0,
                    guess=guess,
                    heard=heard,
                )
            )
        await db.commit()


# Heard only where the analysis was sure: it should ask for more before it says yes.
CLEARER = [(7, True)] * 10 + [(9, True)] * 5 + [(5, False)] * 8 + [(4, False)] * 7


def test_learning_where_an_instrument_plays() -> None:
    learn = sonic_instruments.learn
    assert sonic_instruments.SAYS_YES == 4
    assert learn(CLEARER) == 6
    # Too few to go by, or all of a kind: it keeps the line it started with.
    assert learn(CLEARER[:-1]) is None
    assert learn([(7, True)] * 40) is None
    assert learn([(7, True)] * 4 + [(1, False)] * 40) is None
    # Heard in the faint stretches too: it says yes from lower down.
    faint = [(2, True)] * 10 + [(6, True)] * 10 + [(1, False)] * 5 + [(0, False)] * 5
    assert learn(faint) == 2
    # Where any of several lines would do, the one it started with.
    assert learn([(8, True)] * 15 + [(1, False)] * 15) == 4
    # Saying yes wrongly costs more than missing some: of a line that lets two wrong yeses
    # in and one that misses two, the second.
    near = [(6, True)] * 20 + [(5, True)] * 2 + [(5, False)] * 2 + [(1, False)] * 10
    assert learn(near) == 6


def test_the_stretches_of_a_kind() -> None:
    assert sonic_hear.SAYS_YES == 4 and sonic_hear.SURE == 6
    # Sure of: not a track's first or last stretch when there are others.
    assert sonic_hear._spots("9000077779", 6, 9) == [5, 6, 7, 8]
    assert sonic_hear._spots("9000000000", 6, 9) == [0]
    assert sonic_hear._spots("0034560000", 3, 5) == [2, 3, 4]


async def test_stretches_are_drawn_as_contrasts(app: FastAPI, plex: FakePlex) -> None:
    await owner_with_own_library(app)
    library_id = await analysed()
    rng = random.Random(1)  # noqa: S311 (a draw, not a secret)
    async with get_sessionmaker()() as db:

        async def draw(kind: str, had: set[str] | None = None) -> tuple[str, int, int] | None:
            return await sonic_hear._draw(db, library_id, HAMMOND, kind, had or set(), rng)

        # What it's sure of, and what's at the edge of what it counts.
        sure = await draw("sure")
        assert sure is not None and sure[0] == audio(303) and 5 <= sure[1] <= 8 and sure[2] == 7
        assert await draw("edge") == (audio(304), 8, 4)
        # Another instrument's clearest stretch: the saxophone's, where it hears no Hammond.
        other = await draw("other")
        assert other is not None and (other[0], other[2]) == (audio(301), 0)
        # From anywhere: any analysed track, with whatever it said of that stretch.
        found = await draw("any")
        assert found is not None and 1 <= found[1] <= 8
        # Never a track this listener has had for the instrument.
        assert await draw("sure", {audio(303)}) is None
        assert await draw("any", {audio(k) for k in (300, 301, 303, 304, 305)}) is None
        # Taught to say yes from 6: 303's 7s are at its edge now, and it's sure of nothing.
        edge = await sonic_hear._draw(db, library_id, HAMMOND, "edge", set(), rng, 6)
        assert edge is not None and edge[0] == audio(303) and edge[2] == 7
        assert await sonic_hear._draw(db, library_id, HAMMOND, "sure", set(), rng, 6) is None


async def test_answering_and_the_tally(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    friend = await signed_in(app, "friend", admin=owner)
    friend_sid = await connection(friend)
    await run_queued_syncs()
    await analysed()
    url = f"/api/libraries/{sid}/sonic/instruments/{HAMMOND}/rounds"
    assert (await owner.get(url)).json() == {
        "said_yes": 0,
        "right_yes": 0,
        "said_no": 0,
        "missed": 0,
        "answers": 0,
        "needed": 30,
        "taught": None,
    }

    # Every analysed track once, a stretch of each; then there's nothing left to ask.
    seen = []
    for _ in range(5):
        got = await owner.post(f"{url}/next", headers=CSRF)
        assert got.status_code == 200, got.text
        found = got.json()
        assert found["seconds"] == 10 and found["start_ms"] % 10_000 == 0
        key = found["track"]["item_key"]
        seen.append(key)
        # (This listener hears the Hammond in Lucky, 303, and in Karma Police, 301.)
        answer = await owner.post(
            f"{url}/{found['id']}", json={"heard": key in (303, 301)}, headers=CSRF
        )
        assert answer.status_code == 200, answer.text
        # What the analysis had made of the stretch: yes in 303 (unless it drew the quiet
        # first half) and at 304's edge.
        if key == 303:
            assert answer.json()["said"] == (found["start_ms"] >= 50_000)
        elif key != 304:
            assert answer.json() == {"said": False}
        again = await owner.post(f"{url}/{found['id']}", json={"heard": True}, headers=CSRF)
        assert again.status_code == 409
    assert sorted(seen) == [300, 301, 303, 304, 305]
    assert (await owner.post(f"{url}/next", headers=CSRF)).json() is None

    tally = (await owner.get(url)).json()
    assert tally["said_yes"] + tally["said_no"] == 5
    assert tally["right_yes"] <= tally["said_yes"] <= 2
    # It never said yes to the saxophone track, where this listener heard a Hammond.
    assert tally["missed"] >= 1
    assert (tally["answers"], tally["taught"]) == (5, None)

    # One left unanswered is dropped; another instrument's rounds are its own.
    sax = f"/api/libraries/{sid}/sonic/instruments/Saxophone/rounds"
    first = (await owner.post(f"{sax}/next", headers=CSRF)).json()
    second = (await owner.post(f"{sax}/next", headers=CSRF)).json()
    gone = await owner.post(f"{sax}/{first['id']}", json={"heard": True}, headers=CSRF)
    assert gone.status_code == 404
    wrong = await owner.post(f"{url}/{second['id']}", json={"heard": True}, headers=CSRF)
    assert wrong.status_code == 404

    # Start over: the answers go, and the tracks can be asked about again.
    assert (await owner.delete(url, headers=CSRF)).status_code == 204
    assert (await owner.get(url)).json()["said_yes"] == 0
    assert (await owner.post(f"{url}/next", headers=CSRF)).json() is not None

    # For the server's owner, as the other rounds are.
    theirs = f"/api/libraries/{friend_sid}/sonic/instruments/{HAMMOND}/rounds"
    assert (await friend.get(theirs)).status_code == 403
    assert (await friend.post(f"{theirs}/next", headers=CSRF)).status_code == 403


async def test_the_answers_teach_it(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    await run_queued_syncs()
    library_id = await analysed()
    url = f"/api/libraries/{sid}/sonic/instruments/{HAMMOND}/rounds"
    await taught(library_id, HAMMOND, CLEARER)
    await taught(library_id, "Saxophone", [(8, True)] * 15 + [(1, False)] * 15)
    async with get_sessionmaker()() as db:
        assert await sonic_instruments.lines(db, library_id) == {HAMMOND: 6, "Saxophone": 4}
        assert await sonic_instruments.line(db, library_id, "Theremin") == 4
    tally = (await owner.get(url)).json()
    assert (tally["answers"], tally["needed"], tally["taught"]) == (30, 30, "stricter")
    # The tally goes by the line now: the 5s and 4s it said yes to are no's.
    assert (tally["said_yes"], tally["right_yes"], tally["said_no"]) == (15, 15, 15)
    sax = f"/api/libraries/{sid}/sonic/instruments/Saxophone/rounds"
    assert (await owner.get(sax)).json()["taught"] == "same"
    # And so does what it says of a new round: Glory Box's 4 isn't a yes any more.
    for _ in range(5):
        found = (await owner.post(f"{url}/next", headers=CSRF)).json()
        answer = await owner.post(f"{url}/{found['id']}", json={"heard": False}, headers=CSRF)
        if found["track"]["item_key"] == 304:
            assert answer.json() == {"said": False}
