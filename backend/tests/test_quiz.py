"""The quiz: questions only on what the data proves, levels by familiarity, and a game of
ten questions answered one at a time with the answers kept on the server."""

from __future__ import annotations

import datetime as dt
import itertools
import random

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from humpback import quiz
from humpback.db import get_sessionmaker
from humpback.db.models import ArtistYears, BandMembers, QuizGame, TrackLyrics
from humpback.quiz import AlbumFacts, ArtistFacts, Familiar, QuizData, TrackFacts
from tests.fakes import CSRF
from tests.own import change, owner_with_own_library, signed_in


def seeded(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 - a game's choices, not a secret


def _band(key: int, title: str, *members: str) -> ArtistFacts:
    return ArtistFacts(
        key=key,
        title=title,
        thumb=f"/thumb/{key}",
        members=tuple((f"mb-{m}", m, None) for m in members),
    )


def test_a_member_question_proves_its_wrong_choices() -> None:
    data = QuizData(
        artists={
            1: _band(1, "Blur", "Damon", "Graham", "Alex", "Dave"),
            2: _band(2, "Gorillaz", "Damon", "Jamie"),  # Damon's in both
            3: _band(3, "Oasis", "Liam", "Noel"),
            4: _band(4, "Pulp", "Jarvis", "Candida"),
        }
    )
    for seed in range(30):
        q = quiz.members_question(data, data.artists[1], seeded(seed), "medium")
        assert q is not None
        assert q.prompt == "Who has been a member of Blur?"
        right = q.choices[q.answer].label
        assert right in {"Damon", "Graham", "Alex", "Dave"}
        wrong = {c.label for i, c in enumerate(q.choices) if i != q.answer}
        # Never one of Blur's own, even one listed in another band too.
        assert not wrong & {"Damon", "Graham", "Alex", "Dave"}
        assert len(wrong) == 3


def test_a_lyrics_question_proves_its_wrong_choices() -> None:
    data = QuizData(
        artists={1: ArtistFacts(1, "Radiohead", None), 2: ArtistFacts(2, "Portishead", None)},
        tracks=[
            TrackFacts(10, "Karma Police", 1, None, "This is what you get\nWhen you mess with us"),
            # Has the same line: never a wrong choice for it.
            TrackFacts(11, "Live Karma", 1, None, "This is what you get\nAnd more"),
            TrackFacts(
                12, "Lucky", 1, None, "I'm on a roll this time\nIt's gonna be a glorious day"
            ),
            TrackFacts(
                13, "Glory Box", 2, None, "I'm so tired of playing\nGive me a reason to love you"
            ),
            TrackFacts(14, "Roads", 2, None, "Oh can't anybody see\nWe've got a war to fight"),
        ],
    )
    for seed in range(30):
        q = quiz.lyrics_question(data, data.tracks[0], seeded(seed), "easy")
        assert q is not None
        assert q.choices[q.answer].label == "Karma Police"
        assert q.quote in {"This is what you get", "When you mess with us"}
        labels = {c.label for c in q.choices}
        if q.quote == "This is what you get":
            assert "Live Karma" not in labels
        # The artist's own tracks first: Lucky's always there.
        assert "Lucky" in labels


def test_lines_with_the_title_in_them_are_not_asked() -> None:
    track = TrackFacts(1, "Glory Box", 1, None, "Give me a reason to love you\nGlory box it is\nOk")
    assert quiz.lyric_lines(track) == ["Give me a reason to love you"]


def test_year_choices_are_apart_by_level_and_never_ahead() -> None:
    for seed in range(50):
        rng = seeded(seed)
        for level, (low, high) in quiz.YEAR_STEPS.items():
            years, place = quiz._years(2024, level, rng, 2026)
            assert years[place] == 2024
            assert max(years) <= 2026
            steps = {b - a for a, b in itertools.pairwise(years)}
            assert len(steps) == 1 and low <= steps.pop() <= high


def test_levels_ask_about_the_familiar_first() -> None:
    known = [Familiar(scrobbles=n, popularity=n) for n in range(9)]
    easy, rest = quiz.by_level(known, lambda f: f, "easy")
    assert {f.scrobbles for f in easy} == {8, 7, 6}
    assert len(rest) == 6
    hard, _ = quiz.by_level(known, lambda f: f, "hard")
    assert {f.scrobbles for f in hard} == {0, 1, 2}


def test_a_quiz_uses_only_kinds_with_enough_data() -> None:
    data = QuizData(
        artists={
            k: ArtistFacts(k, f"Artist {k}", None, country=c, started=1980 + k)
            for k, c in enumerate(["GB", "US", "SE", "NO", "IS"], start=1)
        },
        albums=[AlbumFacts(100 + k, f"Album {k}", None, 1, 1990 + k) for k in range(3)],
    )
    assert data.ready() == ["country", "started"]  # three albums aren't enough
    questions = quiz.make_quiz(data, "medium", seeded(1))
    assert len(questions) == 5  # one about each artist
    assert {q.kind for q in questions} <= {"country", "started"}
    assert len({q.subject for q in questions}) == 5


def test_points_for_right_and_quick() -> None:
    assert quiz.points(False, 0) == 0
    assert quiz.points(True, 0) == 200
    assert quiz.points(True, 10_000) == 150
    assert quiz.points(True, 60_000) == 100


# --- a game ------------------------------------------------------------------------------

BANDS = {f"Band {i}": 1100 + i for i in range(8)}
ALBUMS = {f"Album {i}": 1200 + i for i in range(8)}
LYRICS = [
    "We walked along the harbour wall tonight",
    "Every lantern on the hill was burning low",
    "Tell me where the river goes in winter",
    "I left my coat beside the open door",
    "The radio was playing something old and slow",
    "Count the stars before the morning takes them",
    "She painted every window in the house bright blue",
    "Nobody remembers how the story started",
]


def _more() -> dict[int, dict[str, object]]:
    """Eight bands, each with an album (a year each) and two tracks."""
    out: dict[int, dict[str, object]] = {}
    for i in range(8):
        for n in (1, 2):
            out[3100 + i * 2 + n] = {
                "title": f"Song {i}-{n}",
                "artist": f"Band {i}",
                "albumartist": f"Band {i}",
                "album": f"Album {i}",
                "date": str(1980 + i * 3),
                "track": n,
                "disc": 1,
                "genre": ["Rock"],
            }
    return out


async def _facts(sid: int) -> None:
    """Members, years active, countries, and lyrics for the eight bands."""
    now = dt.datetime.now(dt.UTC)
    for key in BANDS.values():
        await change("artists", key, mbid=f"00000000-0000-0000-0000-00000000{key}")
    async with get_sessionmaker()() as db:
        # These tables outlive each test, so another test's facts may name the base artists.
        ours = [f"00000000-0000-0000-0000-00000000{key}" for key in BANDS.values()]
        for sql in (
            "DELETE FROM artist_years WHERE mbid IN (SELECT mbid FROM artists)"
            " AND NOT (mbid = ANY(:ours))",
            "DELETE FROM band_members WHERE mbid IN (SELECT mbid FROM artists)"
            " AND NOT (mbid = ANY(:ours))",
            "DELETE FROM artist_areas WHERE key IN (SELECT 'mbid:' || mbid FROM artists)"
            " AND NOT (substr(key, 6) = ANY(:ours))",
        ):
            await db.execute(text(sql), {"ours": ours})
        for i, key in enumerate(BANDS.values()):
            mbid = f"00000000-0000-0000-0000-00000000{key}"
            await db.merge(
                BandMembers(
                    mbid=mbid,
                    is_group=True,
                    members=[{"mbid": f"m-{i}-{n}", "name": f"Player {i}-{n}"} for n in range(3)],
                    checked_at=now,
                )
            )
            await db.merge(ArtistYears(mbid=mbid, periods=[[1975 + i * 3, None]], checked_at=now))
            await db.execute(
                text(
                    "INSERT INTO artist_areas (key, country_code, checked_at)"
                    " VALUES (:key, :code, now())"
                    " ON CONFLICT (key) DO UPDATE SET country_code = EXCLUDED.country_code"
                ),
                {"key": f"mbid:{mbid}", "code": ["GB", "US", "SE", "NO"][i % 4]},
            )
        files = (
            await db.execute(
                text("SELECT id, item_key FROM media_files WHERE item_key BETWEEN 3100 AND 3199")
            )
        ).all()
        for n, (file_id, _key) in enumerate(sorted(files, key=lambda f: f[1])):
            db.add(
                TrackLyrics(
                    media_file_id=file_id,
                    library_id=sid,
                    status="plain",
                    plain=f"{LYRICS[n % len(LYRICS)]}\nLine {n} of nothing much at all",
                    looked_up_at=now,
                )
            )
        await db.commit()


@pytest.mark.db
async def test_no_quiz_without_enough_to_ask(app: FastAPI) -> None:
    owner, sid = await owner_with_own_library(app)  # two studio albums, nothing else
    resp = await owner.post(f"/api/libraries/{sid}/quiz", json={"level": "easy"}, headers=CSRF)
    assert resp.status_code == 409
    assert (await owner.get("/api/quiz/leaderboard")).json() == []


@pytest.mark.db
async def test_a_game_of_the_quiz(app: FastAPI) -> None:
    owner, sid = await owner_with_own_library(app, _more(), BANDS | ALBUMS)

    # Only the albums' years so far: a game of those.
    kinds = {k["kind"]: k for k in (await owner.get(f"/api/libraries/{sid}/quiz/kinds")).json()}
    assert kinds["members"]["have"] == 0 and kinds["members"]["need"] == 4
    resp = await owner.post(f"/api/libraries/{sid}/quiz", json={"level": "easy"}, headers=CSRF)
    assert resp.status_code == 201, resp.text
    assert {q["kind"] for q in resp.json()["questions"]} == {"album_year"}

    await _facts(sid)
    kinds = {k["kind"]: k for k in (await owner.get(f"/api/libraries/{sid}/quiz/kinds")).json()}
    assert kinds["members"]["have"] == 8
    assert kinds["started"]["have"] == 8
    assert kinds["country"]["have"] == 4
    assert kinds["lyrics"]["have"] == 16
    assert kinds["album_year"]["have"] >= 8

    resp = await owner.post(f"/api/libraries/{sid}/quiz", json={"level": "hard"}, headers=CSRF)
    assert resp.status_code == 201, resp.text
    game = resp.json()
    assert game["seconds"] == 20 and len(game["questions"]) == 10
    assert all(len(q["choices"]) == 4 for q in game["questions"])
    assert all("answer" not in q for q in game["questions"])  # kept on the server

    async with get_sessionmaker()() as db:
        stored = await db.get(QuizGame, game["id"])
        assert stored is not None
        answers = [q["answer"] for q in stored.questions]

    # Someone else can't answer it; answers go in order.
    friend = await signed_in(app, "friend", admin=owner)
    url = f"/api/quiz/{game['id']}/answers"
    assert (
        await friend.post(url, json={"question": 0, "choice": 0, "ms": 1}, headers=CSRF)
    ).status_code == 404
    assert (
        await owner.post(url, json={"question": 1, "choice": 0, "ms": 1}, headers=CSRF)
    ).status_code == 409

    score = 0
    for i, right in enumerate(answers):
        # Right and quick, then right and slow, wrong, and out of time in turn.
        choice, ms = [(right, 0), (right, 10_000), ((right + 1) % 4, 1000), (None, 20_000)][i % 4]
        resp = await owner.post(url, json={"question": i, "choice": choice, "ms": ms}, headers=CSRF)
        assert resp.status_code == 200, resp.text
        out = resp.json()
        assert out["answer"] == right
        assert out["points"] == [200, 150, 0, 0][i % 4]
        score += out["points"]
        assert out["score"] == score
        assert out["finished"] == (i == 9)
    assert (
        await owner.post(url, json={"question": 10, "choice": 0, "ms": 1}, headers=CSRF)
    ).status_code == 409

    board = (await owner.get("/api/quiz/leaderboard")).json()
    assert len(board) == 1
    row = board[0]
    assert row["you"] and row["games"] == 1 and row["points"] == score == 1050
    assert row["correct"] == 6 and row["questions"] == 10 and row["best_score"] == score
    assert (await owner.get("/api/quiz/leaderboard?level=easy")).json() == []


@pytest.mark.db
async def test_quiz_questions_follow_the_rule(app: FastAPI) -> None:
    """Every question in a few games: its right answer is the data's."""
    owner, sid = await owner_with_own_library(app, _more(), BANDS | ALBUMS)
    await _facts(sid)
    for level in ("easy", "medium", "hard"):
        resp = await owner.post(f"/api/libraries/{sid}/quiz", json={"level": level}, headers=CSRF)
        assert resp.status_code == 201, resp.text
        async with get_sessionmaker()() as db:
            stored = await db.get(QuizGame, resp.json()["id"])
            assert stored is not None
            for q in stored.questions:
                right = q["choices"][q["answer"]]
                key = q["subject"].split(":")[1]
                if q["kind"] == "album_year":
                    year = await db.scalar(
                        text("SELECT year FROM albums WHERE item_key = :k"), {"k": int(key)}
                    )
                    assert right["label"] == str(year)
                elif q["kind"] == "started":
                    i = int(key) - 1100
                    assert right["label"] == str(1975 + i * 3)
                elif q["kind"] == "country":
                    i = int(key) - 1100
                    assert right["country"] == ["GB", "US", "SE", "NO"][i % 4]
                elif q["kind"] == "members":
                    i = int(key) - 1100
                    assert right["label"].startswith(f"Player {i}-")
                    for c in q["choices"]:
                        if c is not right:
                            assert not c["label"].startswith(f"Player {i}-")
                elif q["kind"] == "lyrics":
                    title = await db.scalar(
                        text("SELECT title FROM tracks WHERE item_key = :k"), {"k": int(key)}
                    )
                    assert right["label"] == title
