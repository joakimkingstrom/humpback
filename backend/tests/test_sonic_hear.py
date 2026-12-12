"""Is it there? Rounds that check what the analysis hears, stretch by stretch."""

from __future__ import annotations

import random

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import sonic_hear
from humpback.db import get_sessionmaker
from humpback.db.models import Library, Track, TrackAnalysis, TrackInstrument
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
            db.add(TrackAnalysis(library_id=library_id, rating_key=key, audio_id=audio(key)))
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
    }

    # Every analysed track once, a stretch of each; then there's nothing left to ask.
    seen = []
    for _ in range(5):
        got = await owner.post(f"{url}/next", headers=CSRF)
        assert got.status_code == 200, got.text
        found = got.json()
        assert found["seconds"] == 10 and found["start_ms"] % 10_000 == 0
        key = found["track"]["rating_key"]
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
