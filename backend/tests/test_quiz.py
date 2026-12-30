"""The quiz: questions only on what the data proves, levels by familiarity, and a game of
ten questions answered one at a time with the answers kept on the server."""

from __future__ import annotations

import dataclasses
import datetime as dt
import itertools
import random

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from humpback import quiz
from humpback.db import get_sessionmaker
from humpback.db.models import ArtistYears, BandMembers, QuizGame, TrackLyrics
from humpback.quiz import (
    AlbumFacts,
    ArtistFacts,
    Familiar,
    NumberOneFacts,
    QuizData,
    TrackFacts,
)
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
        q = quiz.lyrics_question(data, data.tracks[0], seeded(seed), quiz.HARDNESS["hard"])
        assert q is not None
        assert q.choices[q.answer].label == "Karma Police"
        assert q.quote in {"This is what you get", "When you mess with us"}
        labels = {c.label for c in q.choices}
        if q.quote == "This is what you get":
            assert "Live Karma" not in labels
        # The artist's own tracks first: Lucky's always there.
        assert "Lucky" in labels


def _known(n: int) -> TrackFacts:
    return TrackFacts(n, f"Song {n}", n % 200, None, "", Familiar(popularity=n))


def _hits(tracks: list[TrackFacts], artists: dict[int, Familiar]) -> dict[quiz.Fixed, list[int]]:
    found = quiz.hits(tracks, lambda t: t.familiar, lambda t: (t.artist, t.title), artists)
    return {level: [t.key for t in level_tracks] for level, level_tracks in found.items()}


def test_lyrics_are_only_asked_about_for_hits() -> None:
    # 2,000 artists, the first 200 the best known, with 20,000 tracks between them.
    artists = {n: Familiar(popularity=5000 - n) for n in range(2000)}
    levels = _hits([_known(n) for n in range(20_000)], artists)
    reach = {"easy": (25, 19_500), "medium": (50, 19_000), "hard": (100, 18_000)}
    for level, keys in levels.items():
        artist, track = reach[level]
        assert len(keys) >= quiz.HITS_LEAST
        assert all(k % 200 < artist and k >= track for k in keys)
    # Each takes over where the one before ends.
    assert not set(levels["easy"]) & set(levels["medium"])
    assert not set(levels["medium"]) & set(levels["hard"])
    assert not any(k % 200 < 25 and k >= 19_500 for k in levels["medium"] + levels["hard"])


def test_the_hits_of_a_small_library() -> None:
    # Too few for a tenth to be anything to ask about: a third each, the best known first.
    artists = {n: Familiar(popularity=9 - n) for n in range(3)}
    tracks = [
        TrackFacts(n, f"Song {n}", n % 3, None, "", Familiar(popularity=100 - n)) for n in range(9)
    ]
    levels = _hits(tracks, artists)
    assert sorted(k for keys in levels.values() for k in keys) == list(range(9))
    assert {len(keys) for keys in levels.values()} == {3}
    assert levels["easy"][0] == 0
    # Without anyone's counts, what the player plays decides.
    plays = [TrackFacts(n, f"Song {n}", 0, None, "", Familiar(scrobbles=n)) for n in range(6)]
    assert _hits(plays, {0: Familiar()})["easy"] == [5, 4]
    # A song on two albums is one song.
    twice = [*plays, TrackFacts(9, "Song 5", 0, None, "", Familiar(scrobbles=1))]
    assert 9 not in {k for keys in _hits(twice, {0: Familiar()}).values() for k in keys}
    assert _hits([], {}) == {"easy": [], "medium": [], "hard": []}


SUNG = """[Verse 1]
Six in the morning and the kettle's on
The cat has stolen my chair
Oh no
The window's open and the rain comes in

Slow Kettle, sing to me
Nobody's hurrying anywhere
"""


def _sung(opening: bool = False) -> QuizData:
    others = [
        TrackFacts(n, f"Other {n}", 1, None, f"Something else entirely {n}") for n in range(2, 6)
    ]
    asked = TrackFacts(1, "Slow Kettle", 1, None, SUNG.partition("\n")[2], opening=opening)
    return QuizData(artists={1: ArtistFacts(1, "Mumbling Feet", None)}, tracks=[asked, *others])


def test_easier_levels_show_more_lines() -> None:
    data = _sung()
    for level, lines in {"easy": 4, "medium": 2, "hard": 1}.items():
        for seed in range(20):
            q = quiz.lyrics_question(data, data.tracks[0], seeded(seed), quiz.HARDNESS[level])
            assert q is not None and q.quote is not None
            assert len(q.quote.splitlines()) == lines
            assert "Slow Kettle" not in q.quote and "" not in q.quote.splitlines()
            assert q.prompt == (
                "Which track has this line?" if lines == 1 else "Which track has these lines?"
            )
    # Never a run over an empty line, a heading, the title, or the same line twice.
    track = TrackFacts(1, "Slow Kettle", 1, None, SUNG)
    assert quiz.lyric_lines(track, 4) == ["\n".join(SUNG.splitlines()[1:5])]
    again = TrackFacts(1, "Hey", 1, None, "Round and round we go\nRound and round we go")
    assert quiz.lyric_lines(again, 2) == []


def test_a_known_first_line_is_asked_about_by_itself() -> None:
    data = _sung(opening=True)
    for level in quiz.HARDNESS.values():
        q = quiz.lyrics_question(data, data.tracks[0], seeded(1), level)
        assert q is not None
        assert q.prompt == "Which track starts with this line?"
        assert q.quote == "Six in the morning and the kettle's on"
    # Not a heading, a credit, or a line with the title or the artist in it.
    for first in (
        "[Verse 1]",
        "Words by: someone or other",
        "Here's Slow Kettle for you",
        "We are the Mumbling Feet tonight",
        "Oh no",
    ):
        track = TrackFacts(1, "Slow Kettle", 1, None, f"{first}\nThe cat has stolen my chair")
        assert quiz.opening_line(track, "Mumbling Feet") is None


def _band_now(key: int, title: str, now: tuple[str, ...], *before: str) -> ArtistFacts:
    everyone = tuple((f"{key}-{n}", n, None) for n in (*now, *before))
    return ArtistFacts(key, title, f"/thumb/{key}", members=everyone, now=now)


def test_a_bands_first_names() -> None:
    asked = _band_now(1, "Steel Blimp", ("Ann Ek", "Bo Ny", "Cy Oz", "Di Pu"), "Old Hand")
    # Shares three of the four names, one of them a past member's: it could be right.
    near = _band_now(2, "Near Miss", ("Ann Abe", "Bo Beck", "Zed Zoo"), "Cy Cole")
    others = [_band_now(k, f"Band {k}", ("Eve A", "Flo B", "Ann C")) for k in range(3, 6)]
    data = QuizData(artists={a.key: a for a in (asked, near, *others)})
    for seed in range(20):
        q = quiz.names_question(data, asked, seeded(seed), 0.1)
        assert q is not None and q.picture is None
        assert q.prompt == "Which band's members are called Ann, Bo, Cy, and Di?"
        assert q.choices[q.answer].label == "Steel Blimp"
        assert "Near Miss" not in {c.label for c in q.choices}
    # One that's split up goes by everyone; its own name mustn't have one of theirs in it.
    apart = _band_now(9, "Gone", (), "Ann Ek", "Bo Ny", "Cy Oz")
    data.artists[9] = apart
    q = quiz.names_question(data, apart, seeded(1), 0.1)
    assert q is not None and q.prompt.startswith("Which band had members called Ann, Bo, and Cy")
    assert quiz.first_names(_band_now(9, "Ann's Army", ("Ann Ek", "Bo Ny", "Cy Oz"))) == ()
    assert quiz.first_names(_band_now(9, "Duo", ("Ann Ek", "Bo Ny"))) == ()


def test_what_a_bands_members_are_called() -> None:
    asked = _band_now(1, "Steel Blimp", ("Ann Ek", "Bo Ny", "Cy Oz", "Di Pu"), "Eve Old")
    # Two of three are in the band, one of them once: it could pass for right.
    near = _band_now(2, "Near Miss", ("Ann Abe", "Eve Beck", "Zed Zoo"))
    others = [
        _band_now(k, f"Band {k}", (f"Fay{k} A", "Flo B", "Ann C", "Gus D")) for k in (3, 4, 5)
    ]
    data = QuizData(artists={a.key: a for a in (asked, near, *others)})
    for seed in range(20):
        q = quiz.called_question(data, asked, seeded(seed), 0.1)
        assert q is not None and q.kind == "names"
        assert q.prompt == "What are the members of Steel Blimp called?"
        assert q.choices[q.answer].label == "Ann, Bo, Cy, and Di"
        assert "Ann, Eve, and Zed" not in {c.label for c in q.choices}


def test_which_band_someone_has_been_in() -> None:
    bands = [_band_now(k, f"Band {k}", (f"Pat P{k}", f"Kim K{k}")) for k in range(1, 6)]
    # The same name in another band's list (another person or not), or in its title.
    bands[1] = _band_now(2, "Band 2", ("Pat P1", "Kim K2"))
    bands.append(_band_now(6, "The Pat Trio", ("Lee 6", "Kim 6")))
    data = QuizData(artists={b.key: b for b in bands})
    people = set()
    for seed in range(40):
        q = quiz.member_of_question(data, bands[0], seeded(seed), 0.5)
        if q is None:
            people.add("Pat P1")
            continue
        people.add(q.prompt.removeprefix("Which band has ").split(" been")[0])
        assert q.choices[q.answer].label == "Band 1"
        assert "Pat P1" not in q.prompt or "Band 2" not in {c.label for c in q.choices}
        assert "Pat" not in q.prompt or "The Pat Trio" not in {c.label for c in q.choices}
    assert people == {"Pat P1", "Kim K1"}
    # Nobody the band is named after.
    named = _band_now(9, "The Kim Kay Band", ("Kim Kay", "Joe Doe"))
    made = [quiz.member_of_question(data, named, seeded(s), 0.5) for s in range(10)]
    assert all(q is not None and "Joe Doe" in q.prompt for q in made)


def test_years_and_countries_the_other_way_round() -> None:
    codes = ("SE", "US", "GB", "NO")
    artists = {
        n: ArtistFacts(n, f"Act {n}", None, country=codes[n % 4], started=1960 + n % 8)
        for n in range(24)
    }
    albums = [AlbumFacts(n + 100, f"Album {n}", None, n, 1990 + n % 6) for n in range(24)]
    data = QuizData(artists=artists, albums=albums)
    for seed in range(30):
        for hard in quiz.HARDNESS.values():
            q = quiz.album_of_year_question(data, albums[7], seeded(seed), hard)
            assert q is not None and q.prompt == "Which album came out in 1991?"
            years = [next(a.year for a in albums if a.title == c.label) for c in q.choices]
            assert years.count(1991) == 1 and years[q.answer] == 1991
            q = quiz.started_in_question(data, artists[3], seeded(seed), hard)
            assert q is not None and q.prompt == "Who started out in 1963?"
            starts = [
                next(a.started for a in artists.values() if a.title == c.label) for c in q.choices
            ]
            assert starts.count(1963) == 1 and starts[q.answer] == 1963
            q = quiz.from_country_question(data, artists[1], seeded(seed), hard)
            assert q is not None and q.prompt == "Which of these is from the United States?"
            places = [
                next(a.country for a in artists.values() if a.title == c.label) for c in q.choices
            ]
            assert places.count("US") == 1 and places[q.answer] == "US"


def test_who_plays_what() -> None:
    assert quiz.instruments_of(["drums (drum set)", "lead vocals"]) == {"drums"}
    assert quiz.instruments_of(["electric bass guitar"]) == {"bass"}
    assert quiz.instruments_of(["drum machine", "background vocals"]) == set()
    names = ("Ann Ek", "Bo Ny", "Cy Oz", "Di Pu", "Ed Qu")
    band = dataclasses.replace(
        _band_now(1, "Steel Blimp", names[:4], names[4]),
        plays={
            "1-Ann Ek": ("lead vocals",),
            "1-Bo Ny": ("guitar",),
            "1-Cy Oz": ("bass guitar", "keyboard"),
            "1-Di Pu": ("drums (drum set)",),
            "1-Ed Qu": ("electric guitar",),
        },
    )
    data = QuizData(artists={1: band})
    seen = set()
    for seed in range(60):
        q = quiz.plays_question(data, band, seeded(seed), 0.5)
        assert q is not None
        seen.add((q.prompt, q.choices[q.answer].label))
        if "keyboards" in q.prompt:  # a singer may play them too
            assert "Ann Ek" not in {c.label for c in q.choices}
    # (Two have played the guitar: who does isn't asked.)
    assert seen == {
        ("Who plays the drums in Steel Blimp?", "Di Pu"),
        ("Who plays the bass in Steel Blimp?", "Cy Oz"),
        ("Who plays the keyboards in Steel Blimp?", "Cy Oz"),
    }
    # Someone not known to play anything isn't a wrong choice.
    few = dataclasses.replace(band, plays={k: v for k, v in band.plays.items() if "Bo" not in k})
    few = dataclasses.replace(few, plays={k: v for k, v in few.plays.items() if "Ed" not in k})
    assert quiz.plays_question(data, few, seeded(1), 0.5) is None


def test_who_has_been_in_both() -> None:
    both = ("p1", "Pat Both", None)
    one = ArtistFacts(1, "First", None, members=(both, ("a", "Al", None), ("b", "Bo", None)))
    # "Al" is in the other's list too, under another ID: perhaps the same person.
    other = ArtistFacts(
        2, "Second", None, members=(both, ("x", "Al", None), ("c", "Cy", None), ("d", "Di", None))
    )
    data = QuizData(artists={1: one, 2: other})
    for seed in range(20):
        q = quiz.both_bands_question(data, one, seeded(seed), 0.5)
        assert q is not None and q.prompt == "Who has been in both First and Second?"
        assert q.choices[q.answer].label == "Pat Both"
        assert {c.label for c in q.choices} == {"Pat Both", "Bo", "Cy", "Di"}


def test_which_came_out_first() -> None:
    artists = {n: ArtistFacts(n, f"Act {n}", None) for n in range(20)}
    albums = [AlbumFacts(n, f"Album {n}", None, n, 1970 + n // 2) for n in range(20)]
    data = QuizData(artists=artists, albums=albums)
    for seed in range(20):
        for hard in quiz.HARDNESS.values():
            q = quiz.first_album_question(data, albums[4], seeded(seed), hard)
            assert q is not None
            years = [next(a.year for a in albums if a.title == c.label) for c in q.choices]
            assert min(y for y in years if y) == years[q.answer] == 1972
            assert years.count(1972) == 1
    assert quiz.first_album_question(data, albums[-1], seeded(1), 0.5) is None


def _discography() -> QuizData:
    artist = ArtistFacts(1, "Act", None)
    lists = {
        10: ("Red", ["Alpha", "Beta", "Red Song", "Gamma", "Delta"]),
        11: ("Blue", ["Epsilon", "Zeta", "Alpha (Live)", "Eta", "Theta"]),
        12: ("Green", ["Iota", "Kappa", "Lambda", "Mu", "Nu"]),
        13: ("Black", ["Xi", "Omicron", "Pi", "Rho", "Sigma"]),
        14: ("White", ["Tau", "Upsilon", "Phi", "Chi", "Psi"]),
        15: ("Red (Deluxe)", ["Alpha", "Beta", "Red Song", "Gamma", "Delta", "Bonus"]),
    }
    return QuizData(
        artists={1: artist},
        covers=[AlbumFacts(k, title, f"/thumb/{k}", 1, None) for k, (title, _) in lists.items()],
        tracklists={
            k: tuple((t, quiz.folded(t.replace("(Live)", ""))) for t in tracks)
            for k, (_, tracks) in lists.items()
        },
    )


def test_which_album_a_track_is_on() -> None:
    data = _discography()
    red = data.covers[0]
    for seed in range(60):
        q = quiz.album_of_track_question(data, red, seeded(seed), 0.5)
        assert q is not None and q.choices[q.answer].label == "Red"
        labels = {c.label for c in q.choices}
        assert "Red Song" not in q.prompt  # it says so itself
        assert "Red (Deluxe)" not in labels
        assert "Alpha" not in q.prompt or "Blue" not in labels  # it's there too, live
        q = quiz.not_on_album_question(data, red, seeded(seed), 0.5)
        assert q is not None and q.prompt == "Which of these isn't on Red by Act?"
        assert q.choices[q.answer].label not in {"Bonus", "Alpha (Live)"}
        on = {t for t, _ in data.tracklists[10]}
        assert [c.label in on for c in q.choices].count(False) == 1


def test_which_is_the_cover() -> None:
    data = _discography()
    for seed in range(20):
        q = quiz.which_cover_question(data, data.covers[0], seeded(seed), 0.9)
        assert q is not None and q.prompt == "Which is the cover of Red by Act?"
        assert [c.label for c in q.choices] == ["Cover 1", "Cover 2", "Cover 3", "Cover 4"]
        assert q.choices[q.answer].picture == "/thumb/10"
        assert "/thumb/15" not in {c.picture for c in q.choices}
        assert q.mask is not None and q.picture is None


def test_whose_song_a_cover_is() -> None:
    songs = [quiz.OriginalFacts(n, f"Song {n}", f"Player {n}", f"Writer{n} Wye") for n in range(8)]
    data = QuizData(originals=songs)
    for seed in range(20):
        q = quiz.original_question(data, songs[2], seeded(seed), 0.5)
        assert q is not None
        assert q.prompt == "Song 2 by Player 2 is a cover. Whose song is it?"
        assert q.choices[q.answer].label == "Writer2 Wye"
        assert len({c.label for c in q.choices}) == 4
    # Two covers of it that don't agree: not asked.
    data.originals.append(quiz.OriginalFacts(99, "Song 2 (Live)", "Else", "Another"))
    assert quiz.original_question(data, songs[2], seeded(1), 0.5) is None


def test_what_comes_next() -> None:
    lyrics = "\n".join(
        [
            "I walked along the river",
            "And never saw the sea",
            "The mountains called my name out",
            "",
            "I walked along the river",
            "The mountains called my name out",
            "A lantern in the window",
            "Was all they left for me",
            "The winter came so early",
        ]
    )
    track = TrackFacts(1, "Tune", 1, None, lyrics)
    data = QuizData(artists={1: ArtistFacts(1, "Act", None)}, tracks=[track])
    lines = [x for x in lyrics.splitlines() if x]
    for seed in range(60):
        q = quiz.next_line_question(data, track, seeded(seed), 0.5)
        assert q is not None and q.prompt == "What comes next in Tune by Act?"
        follow = {b for a, b in itertools.pairwise(lines) if a == q.quote}
        assert [c.label in follow for c in q.choices].count(True) == 1
        assert q.choices[q.answer].label in follow
        assert q.quote != "The mountains called my name out" or "lantern" in str(q.choices)


def test_which_is_the_longest() -> None:
    artists = {n: ArtistFacts(n, f"Act {n}", None) for n in range(12)}
    sounds = [
        quiz.SoundFacts(n, f"Hit {n}", n, "easy", ms=(120 + n * 30) * 1000) for n in range(12)
    ]
    data = QuizData(artists=artists, sounds=sounds)
    for level, hard in quiz.HARDNESS.items():
        for seed in range(20):
            q = quiz.longest_question(data, sounds[-1], seeded(seed), hard)
            assert q is not None and q.choices[q.answer].label == "Hit 11"
            for i, c in enumerate(q.choices):
                if i != q.answer:
                    ms = next(s.ms for s in sounds if s.title == c.label)
                    assert ms <= sounds[-1].ms - quiz.LONGER[level] * 1000
    assert quiz.longest_question(data, sounds[1], seeded(1), 0.1) is None


def test_the_players_own_scrobbles() -> None:
    counts = [100, 90, 60, 50, 30, 20, 10, 9, 8]
    most = tuple(quiz.Scrobbled(quiz.Choice(f"A{n}"), n) for n in counts)
    asked = quiz.HistoryFacts("artists:2020", "Who did you scrobble most in 2020?", most, 0)
    for level, hard in quiz.HARDNESS.items():
        for seed in range(20):
            q = quiz.history_question(QuizData(), asked, seeded(seed), hard)
            assert q is not None and q.choices[q.answer].label == "A100"
            wrong = [int(c.label[1:]) for i, c in enumerate(q.choices) if i != q.answer]
            assert max(wrong) * quiz.MORE[level] <= 100
    days = tuple(quiz.Scrobbled(quiz.Choice(f"D{n}"), n) for n in (0, 20, 60, 300, 800, 900, 1000))
    first = quiz.HistoryFacts("first", "Who did you scrobble first?", days, 0, first=True)
    for level, hard in quiz.HARDNESS.items():
        q = quiz.history_question(QuizData(), first, seeded(3), hard)
        assert q is not None and q.choices[q.answer].label == "D0"
        wrong = [int(c.label[1:]) for i, c in enumerate(q.choices) if i != q.answer]
        assert min(wrong) >= quiz.BEFORE[level]


def test_births_and_deaths() -> None:
    people = {
        n: ArtistFacts(n, f"Singer {n}", f"/thumb/{n}", born=dt.date(1940 + n, 3, n), group=False)
        for n in range(1, 7)
    }
    people[1] = dataclasses.replace(people[1], died=dt.date(1980, 12, 8))
    data = QuizData(artists=people, this_year=2026)
    seen = set()
    for seed in range(60):
        q = quiz.life_question(data, people[1], seeded(seed), 0.5)
        assert q is not None
        right = q.choices[q.answer].label
        seen.add((q.prompt, right))
        assert (q.picture is None) == q.prompt.startswith("Who")
    assert seen == {
        ("When was Singer 1 born?", "1941"),
        ("When did Singer 1 die?", "1980"),
        ("Who was born on 1 March 1941?", "Singer 1"),
    }
    # Someone alive isn't asked about that way, and a band has no birthday.
    prompts = {quiz.life_question(data, people[2], seeded(s), 0.5).prompt for s in range(40)}  # type: ignore[union-attr]
    assert not any("die" in p for p in prompts)
    people[7] = ArtistFacts(7, "A band", None, born=dt.date(1950, 1, 1), group=True)
    assert 7 not in {a.key for a in data.lives()}


def test_whose_albums_came_out_in_these_years() -> None:
    artists = {
        n: ArtistFacts(n, f"Act {n}", None, started=1960 + n * 3, familiar=Familiar(popularity=-n))
        for n in range(1, 12)
    }
    # Has started, by the look of it, but it isn't known when: never a wrong choice.
    artists[20] = ArtistFacts(20, "Unknown", None, familiar=Familiar(popularity=-20))
    albums = [AlbumFacts(100 + y, f"{y}", None, 2, y) for y in (1970, 1971, 1973, 1975)]
    # Known to have started later, but with an older album here: one of the two is wrong.
    albums.append(AlbumFacts(300, "Early", None, 9, 1965))
    data = QuizData(artists=artists, albums=albums)
    assert [a.key for a in data.releasing()] == [2]
    for seed in range(40):
        for hard in quiz.HARDNESS.values():
            q = quiz.released_question(data, artists[2], seeded(seed), hard)
            assert q is not None
            assert q.prompt == "Who released albums in 1970, 1971, 1973, and 1975?"
            assert q.choices[q.answer].label == "Act 2"
            for c in q.choices:
                if c.label != "Act 2":
                    other = next(a for a in artists.values() if a.title == c.label)
                    assert other.started is not None and other.started > 1970 and other.key != 9


def test_a_backwards_question_does_not_say_which_track() -> None:
    artists = {n: ArtistFacts(n, f"Act {n}", None) for n in range(6)}
    sounds = [quiz.SoundFacts(n + 50, f"Hit {n}", n % 6, "easy") for n in range(12)]
    data = QuizData(artists=artists, sounds=sounds)
    q = quiz.backwards_question(data, sounds[0], seeded(2), 0.1)
    assert q is not None and q.sound and q.picture is None
    assert q.choices[q.answer].label == "Hit 0"
    assert len({c.sub for c in q.choices}) == 4  # four different artists
    assert "50" not in str(q.public())


def test_covers_are_hidden_in_different_ways() -> None:
    ways = set()
    for seed in range(80):
        for level, hard in quiz.HARDNESS.items():
            mask = quiz.cover_mask(seeded(seed), hard)
            ways.add(mask["way"])
            assert mask["amount"] == quiz.MASKS[mask["way"]][level]
            pieces = {"easy": 9, "medium": 16, "hard": 25}[level]
            if mask["way"] in ("tiles", "squares"):
                assert sorted(mask["order"]) == list(range(pieces))
            if mask["way"] == "tiles":
                assert all(place != n for n, place in enumerate(mask["order"]))
    assert ways == set(quiz.MASKS)


def test_only_apps_that_know_them_get_the_newer_kinds() -> None:
    people = {n: ArtistFacts(n, f"S {n}", None, born=dt.date(1950, 1, n)) for n in range(1, 9)}
    assert "life" in QuizData(artists=people).ready()
    older = tuple(k for k in quiz.KINDS if k not in quiz.NEWER)
    assert QuizData(artists=people, kinds=older).ready() == []
    assert set(quiz.ALONE) <= set(quiz.NEWER)


def test_a_wrong_choice_has_none_of_the_lines() -> None:
    data = _sung()
    data.tracks.append(TrackFacts(9, "Cover", 1, None, "The cat has stolen my chair\nLa la"))
    for seed in range(20):
        q = quiz.lyrics_question(data, data.tracks[0], seeded(seed), quiz.HARDNESS["easy"])
        assert q is not None and "Cover" not in {c.label for c in q.choices}


def test_lines_with_the_title_in_them_are_not_asked() -> None:
    track = TrackFacts(1, "Glory Box", 1, None, "Give me a reason to love you\nGlory box it is\nOk")
    assert quiz.lyric_lines(track) == ["Give me a reason to love you"]


def test_year_choices_are_apart_by_level_and_never_ahead() -> None:
    for seed in range(50):
        rng = seeded(seed)
        for level, (low, high) in quiz.YEAR_STEPS.items():
            years, place = quiz._years(2024, quiz.HARDNESS[level], rng, 2026)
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


def test_where_from_is_worded_for_a_band_or_a_person() -> None:
    countries = ["GB", "US", "SE", "NO"]
    data = QuizData(
        artists={
            k: ArtistFacts(k, f"Artist {k}", None, country=c, group=g)
            for k, c, g in zip(range(1, 5), countries, [True, False, None, None], strict=True)
        }
    )
    prompts = [
        q.prompt
        for k in range(1, 4)
        if (q := quiz.country_question(data, data.artists[k], seeded(1), 0.5))
    ]
    assert prompts == [
        "Where are Artist 1 from?",
        "Where is Artist 2 from?",
        "Where did Artist 3 start out?",
    ]


def test_where_from_offers_the_countries_with_about_as_many_artists() -> None:
    # Artists by country: US 6, GB 5, SE 4, DE 1, NE 1, BM 1, NO 1.
    countries = ["US"] * 6 + ["GB"] * 5 + ["SE"] * 4 + ["DE", "NE", "BM", "NO"]
    data = QuizData(
        artists={
            k: ArtistFacts(k, f"Artist {k}", None, country=c, group=False)
            for k, c in enumerate(countries, start=1)
        }
    )
    for seed in range(20):
        q = quiz.country_question(data, data.artists[1], seeded(seed), 0.5)
        assert q is not None
        assert q.choices[q.answer].country == "US"
        # GB and SE are closest; then one of the countries with a single artist.
        wrong = {c.country for i, c in enumerate(q.choices) if i != q.answer}
        assert {"GB", "SE"} < wrong
        assert wrong - {"GB", "SE"} <= {"DE", "NE", "BM", "NO"}
        # A country with one artist comes with three others with one.
        q = quiz.country_question(data, data.artists[16], seeded(seed), 0.5)
        assert q is not None
        assert {c.country for c in q.choices} <= {"DE", "NE", "BM", "NO"}


def test_points_for_right_and_quick() -> None:
    assert quiz.points(False, 0) == 0
    assert quiz.points(True, 0) == 200
    assert quiz.points(True, 10_000) == 150
    assert quiz.points(True, 60_000) == 100


# --- album covers ------------------------------------------------------------------------


def _covers() -> QuizData:
    """Six artists, the first with five albums, the rest with one each."""
    artists = {k: ArtistFacts(k, f"Artist {k}", None) for k in range(1, 7)}
    albums = [AlbumFacts(10 + n, f"First {n}", f"/c/1{n}", 1, None) for n in range(5)]
    albums += [AlbumFacts(20 + k, f"Other {k}", f"/c/2{k}", k, None) for k in range(2, 7)]
    return QuizData(artists=artists, covers=albums)


def test_cover_questions_by_level_and_proven() -> None:
    data = _covers()
    album = data.covers[0]
    prompts: dict[str, set[str]] = {}
    for level in ("easy", "medium", "hard"):
        for seed in range(60):
            q = quiz.cover_question(data, album, seeded(seed), quiz.HARDNESS[level])
            assert q is not None and q.picture == album.thumb and q.subject == "album:10"
            prompts.setdefault(level, set()).add(q.prompt)
            right = q.choices[q.answer]
            wrong = [c for i, c in enumerate(q.choices) if i != q.answer]
            if q.prompt == "Whose album is this?":
                assert right.label == "Artist 1"
                assert all(c.label != "Artist 1" for c in wrong)
            elif q.prompt == "Which album is this?":
                assert (right.label, right.sub) == ("First 0", "Artist 1")
                assert all(c.sub != "Artist 1" for c in wrong)  # other artists' albums
            else:
                assert q.prompt == "Which album by Artist 1 is this?"
                assert right.label == "First 0"
                assert {c.label for c in wrong} <= {"First 1", "First 2", "First 3", "First 4"}
            assert all(c.picture is None for c in q.choices)  # a cover would give it away
    # Easy: mostly whose; hard: never whose, sometimes which of the artist's.
    assert prompts["easy"] >= {"Whose album is this?", "Which album is this?"}
    assert "Whose album is this?" not in prompts["hard"]
    assert "Which album by Artist 1 is this?" in prompts["hard"]


def test_editions_are_not_wrong_choices() -> None:
    data = _covers()
    data.covers.append(AlbumFacts(30, "First 0 (Deluxe Edition)", "/c/30", 1, None))
    for seed in range(40):
        q = quiz.cover_question(data, data.covers[0], seeded(seed), quiz.HARDNESS["hard"])
        assert q is not None
        assert all("Deluxe" not in c.label for c in q.choices)


# --- number ones -------------------------------------------------------------------------


def _charts() -> QuizData:
    """Forty weekly number ones from 1975, a different act each (the 21st's again the 1st's)."""
    start = dt.date(1975, 1, 6)
    runs = []
    for i in range(40):
        act = 0 if i == 20 else i
        runs.append(
            NumberOneFacts(
                chart="billboard",
                starts=start + dt.timedelta(weeks=4 * i),
                ends=start + dt.timedelta(weeks=4 * i + 4),
                title=f"Hit {i}",
                artist=f"Act {act}",
                names=frozenset({f"act {act}"}),
            )
        )
    return QuizData(number_ones=runs)


def test_number_one_questions_are_proven() -> None:
    data = _charts()
    asked = set()
    for seed in range(80):
        no1 = data.number_ones[seed % 39]
        q = quiz.number_one_question(data, no1, seeded(seed), quiz.HARDNESS["medium"])
        assert q is not None and q.kind == "number_one"
        asked.add(q.prompt.split(" on the Billboard")[0])
        right = q.choices[q.answer]
        if q.prompt.startswith("Which track"):
            day = dt.datetime.strptime(
                q.prompt.removeprefix("Which track was number one on the Billboard Hot 100 on ")[
                    :-1
                ],
                "%d %B %Y",
            ).date()
            on_day = [n for n in data.number_ones if n.starts <= day < n.ends]
            assert [(n.title, n.artist) for n in on_day] == [(right.label, right.sub)]
            assert len({c.label for c in q.choices}) == 4
        else:
            months = q.prompt.removeprefix("Who had a number one on the Billboard Hot 100 between ")
            first_text, last_text = months[:-1].split(" and ")
            first = dt.datetime.strptime(first_text, "%B %Y").date()
            last = dt.datetime.strptime(last_text, "%B %Y").date()
            after = quiz._add_months(last, 1)
            had = {n.artist for n in data.number_ones if n.starts < after and n.ends > first}
            assert right.label in had
            assert all(c.label not in had for i, c in enumerate(q.choices) if i != q.answer)
    assert asked == {"Which track was number one", "Who had a number one"}


def test_when_it_was_number_one() -> None:
    data = _charts()
    data.this_year = 2026
    # Back at the top years later, and a gap in the list that may hide anything.
    back = dataclasses.replace(
        data.number_ones[4], starts=dt.date(1983, 2, 7), ends=dt.date(1983, 3, 7)
    )
    gap = dataclasses.replace(
        data.number_ones[30], starts=dt.date(1987, 1, 5), ends=dt.date(1989, 1, 2), asked=False
    )
    data.number_ones += [back, gap]
    made = 0
    for seed in range(200):
        for hard in quiz.HARDNESS.values():
            q = quiz.number_one_when_question(data, data.number_ones[4], seeded(seed), hard)
            if q is None:
                continue
            made += 1
            assert q.prompt == "When was Hit 4 by Act 4 number one on the Billboard Hot 100?"
            assert q.choices[q.answer].label == "1975"
            wrong = {int(c.label) for i, c in enumerate(q.choices) if i != q.answer}
            assert not wrong & {1983, 1987, 1988, 1989}
    assert made > 100


def _run(chart: str, year: int, title: str, artist: str, asked: bool = True) -> NumberOneFacts:
    starts = dt.date(year, 5, 1)
    return NumberOneFacts(
        chart, starts, starts + dt.timedelta(weeks=3), title, artist,
        frozenset(quiz.folded(a) for a in artist.split(" & ")), asked=asked,
    )  # fmt: skip


def test_which_charts_it_topped() -> None:
    runs = [
        _run("billboard", 1980, "Only Here", "One"),
        _run("billboard", 1982, "Both Sides (Theme)", "Two & Three"),
        _run("uk", 1983, "Both Sides", "Two"),
        _run("billboard", 1984, "Everywhere", "Four"),
        _run("uk", 1984, "Everywhere", "Four"),
        _run("se", 1985, "Everywhere!", "Four"),
        # Likely the same, but it can't be told: another title by them with a word of it...
        _run("billboard", 1986, "Theme from Summer", "Five"),
        _run("uk", 1986, "Summer Theme", "Five"),
        # ... or the same title by someone the other chart credits otherwise.
        _run("billboard", 1987, "Alone", "Six"),
        _run("se", 1987, "Alone", "The Sixes"),
        *(_run(c, 2020, f"Last {c}", f"Last {c}", False) for c in ("billboard", "uk", "se")),
        _run("billboard", 2019, "Too Recent", "Seven"),
    ]
    data = QuizData(number_ones=runs)
    assert quiz.topped(data, runs[0]) == {"billboard"}
    assert quiz.topped(data, runs[1]) == {"billboard", "uk"}
    assert quiz.topped(data, runs[3]) == {"billboard", "uk", "se"}
    assert quiz.topped(data, runs[6]) is None
    assert quiz.topped(data, runs[8]) is None
    assert quiz.topped(data, runs[-1]) is None
    labels = {
        0: "Only the Billboard Hot 100",
        1: "The Billboard Hot 100 and the UK singles chart",
        3: "All three: Billboard, the UK, and Sweden",
    }
    for n, label in labels.items():
        for seed in range(20):
            q = quiz.number_one_where_question(data, runs[n], seeded(seed), 0.5)
            assert q is not None and q.choices[q.answer].label == label
            assert len({c.label for c in q.choices}) == 4
    # A gap in a chart's list about then: it may have been in it.
    gap = NumberOneFacts(
        "se",
        dt.date(1979, 1, 1),
        dt.date(1981, 1, 1),
        "Old",
        "Old",
        frozenset({"old"}),
        asked=False,
    )
    assert quiz.topped(QuizData(number_ones=[*runs, gap]), runs[0]) is None
    # Two charts make too few choices.
    two = QuizData(number_ones=[r for r in runs if r.chart != "se"])
    assert quiz.number_one_where_question(two, runs[0], seeded(1), 0.5) is None


def test_a_number_one_not_asked_about_still_counts() -> None:
    """The latest number one isn't asked about (it may not have ended), but its act had one
    then: never a wrong choice for those months."""
    data = _charts()
    last = data.number_ones[-1]
    data.number_ones[-1] = NumberOneFacts(**{**last.__dict__, "asked": False})
    assert data.have("number_one") == 39
    overlapping = 0
    for seed in range(200):
        q = quiz.number_one_question(data, data.number_ones[-2], seeded(seed), 0.9)
        assert q is not None
        if q.prompt.startswith("Who had"):
            first_text, last_text = q.prompt.split(" between ")[1][:-1].split(" and ")
            first = dt.datetime.strptime(first_text, "%B %Y").date()
            after = quiz._add_months(dt.datetime.strptime(last_text, "%B %Y").date(), 1)
            if last.starts < after and last.ends > first:
                wrong = [c.label for i, c in enumerate(q.choices) if i != q.answer]
                assert last.artist not in wrong
                overlapping += 1
    assert overlapping


# --- the adaptive level ------------------------------------------------------------------


def test_the_adaptive_level_settles_at_four_in_five() -> None:
    level = 0.5
    for _ in range(4):
        level = quiz.next_level(level, True, 15_000)  # right, not quick
    assert quiz.next_level(level, False, 5_000) == pytest.approx(0.5)
    assert quiz.next_level(0.5, True, 1_000) > quiz.next_level(0.5, True, 15_000)
    assert quiz.next_level(0.05, False, 0) == 0.0
    assert quiz.next_level(0.99, True, 0) == 1.0


def test_the_next_question_is_near_the_level_and_mixes_kinds() -> None:
    bank = [
        {"kind": "cover", "hardness": 0.1},
        {"kind": "cover", "hardness": 0.5},
        {"kind": "lyrics", "hardness": 0.55},
        {"kind": "lyrics", "hardness": 0.9},
    ]
    assert quiz.pick_next(bank, 0.52, []) == 1
    assert quiz.pick_next(bank, 0.52, ["cover"]) == 2  # not the same kind twice in a row
    assert quiz.pick_next(bank, 0.95, ["cover"]) == 3
    assert quiz.pick_next([], 0.5, []) is None


def test_an_adaptive_bank_spreads_over_how_familiar() -> None:
    data = QuizData(
        artists={
            k: ArtistFacts(
                k, f"Artist {k}", None, Familiar(scrobbles=k, popularity=k), started=1960 + k
            )
            for k in range(1, 41)
        }
    )
    bank = quiz.make_bank(data, seeded(3))
    assert len(bank) == quiz.BANK_EACH and {q.kind for q in bank} == {"started"}
    hardness = sorted(q.hardness for q in bank)
    assert hardness[0] < 0.1 and hardness[-1] > 0.9
    # The most played are the easiest.
    easiest = min(bank, key=lambda q: q.hardness)
    assert int(easiest.subject.split(":")[1]) > 36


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
                    error=None,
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
    assert {q["kind"] for q in resp.json()["questions"]} <= {"album_year", "cover"}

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
    await _number_ones()
    kinds = {k["kind"]: k for k in (await owner.get(f"/api/libraries/{sid}/quiz/kinds")).json()}
    assert kinds["number_one"]["have"] == 23  # the latest is left out, and the gap's
    assert kinds["cover"]["have"] >= 8
    seen: set[str] = set()
    for level in ("easy", "medium", "hard", "adaptive", "easy", "hard"):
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
                    if q["prompt"].startswith("Which of these"):
                        assert right["label"] != str(year)
                        continue
                    if q["prompt"].startswith("Which album"):
                        assert q["prompt"] == f"Which album came out in {year}?"
                    else:
                        assert right["label"] == str(year)
                elif q["kind"] == "started":
                    i = int(key) - 1100
                    if q["prompt"].startswith("Who"):
                        assert q["prompt"] == f"Who started out in {1975 + i * 3}?"
                    else:
                        assert right["label"] == str(1975 + i * 3)
                elif q["kind"] == "country":
                    i = int(key) - 1100
                    if q["prompt"].startswith("Which of these"):
                        places = ["the United Kingdom", "the United States", "Sweden", "Norway"]
                        assert q["prompt"] == f"Which of these is from {places[i % 4]}?"
                        continue
                    if int(key) in BANDS.values():
                        assert q["prompt"].startswith("Where are "), q["prompt"]
                    assert right["country"] == ["GB", "US", "SE", "NO"][i % 4]
                elif q["kind"] == "members":
                    i = int(key) - 1100
                    if q["prompt"].startswith("Which band"):
                        assert q["prompt"].startswith(f"Which band has Player {i}-")
                        continue
                    assert right["label"].startswith(f"Player {i}-")
                    for c in q["choices"]:
                        if c is not right:
                            assert not c["label"].startswith(f"Player {i}-")
                elif q["kind"] == "lyrics":
                    title = await db.scalar(
                        text("SELECT title FROM tracks WHERE item_key = :k"), {"k": int(key)}
                    )
                    assert right["label"] == title
                elif q["kind"] == "cover":
                    album, artist = (
                        await db.execute(
                            text(
                                "SELECT al.title, ar.title FROM albums al JOIN artists ar"
                                " ON ar.item_key = al.artist_item_key WHERE al.item_key = :k"
                            ),
                            {"k": int(key)},
                        )
                    ).one()
                    if q["prompt"] == "Whose album is this?":
                        assert right["label"] == artist
                    else:
                        assert right["label"] == album
                elif q["kind"] == "number_one":
                    if q["prompt"].startswith("When"):
                        assert right["label"] == q["subject"].split(":")[2][:4]
                        continue
                    asked = await _number_ones_asked(q["prompt"])
                    assert (right["label"], right["sub"]) in asked
                    for c in q["choices"]:
                        if c is not right:
                            assert (c["label"], c["sub"]) not in asked
                seen.add(q["kind"])
    assert {"cover", "number_one"} <= seen


async def _number_ones() -> None:
    """Billboard's number ones, four weeks each from January 1980, a different act each; the
    run before a two-year gap isn't asked about (it may not have lasted that long)."""
    async with get_sessionmaker()() as db:
        start = dt.date(1980, 1, 7)
        for i in range(25):
            starts = start + dt.timedelta(weeks=4 * i + (104 if i >= 20 else 0))
            await db.execute(
                text(
                    "INSERT INTO number_ones (chart, starts, title, artist, page)"
                    " VALUES ('billboard', :starts, :title, :artist, 'test')"
                ),
                {"starts": starts, "title": f"Hit {i}", "artist": f"Chart Act {i}"},
            )
        await db.commit()


async def _number_ones_asked(prompt: str) -> set[tuple[str, str | None]]:
    """The right choices for a number one question, from the chart: the track on the day
    asked about (title, artist), or each act at number one in the months asked about."""
    async with get_sessionmaker()() as db:
        rows = (
            await db.execute(
                text(
                    "SELECT starts, title, artist, lead(starts) OVER (ORDER BY starts) AS ends"
                    " FROM number_ones WHERE chart = 'billboard'"
                )
            )
        ).all()
    if prompt.startswith("Which track"):
        day = dt.datetime.strptime(prompt.split(" on ")[-1][:-1], "%d %B %Y").date()
        return {(r.title, r.artist) for r in rows if r.starts <= day < r.ends}
    first_text, last_text = prompt.split(" between ")[1][:-1].split(" and ")
    first = dt.datetime.strptime(first_text, "%B %Y").date()
    after = quiz._add_months(dt.datetime.strptime(last_text, "%B %Y").date(), 1)
    return {(r.artist, None) for r in rows if r.ends and r.starts < after and r.ends > first}


@pytest.mark.db
async def test_the_newer_kinds_from_a_library(app: FastAPI) -> None:
    """What's loaded for them, and that your own scrobbles are only asked about when alone."""
    more = _more()
    # Band 0 gets four whole albums, and one with a track missing; and covers of others' songs.
    key = 3150
    for album in range(5):
        for n in range(1, 7):
            if album == 4 and n == 3:
                continue
            key += 1
            more[key] = {
                "title": f"Tune {album}-{n}",
                "artist": "Band 0",
                "albumartist": "Band 0",
                "album": f"Record {album}",
                "date": str(1990 + album),
                "track": n,
                "disc": 1,
                "genre": ["Rock"],
            }
    names = BANDS | ALBUMS | {f"Record {n}": 2150 + n for n in range(5)}
    owner, sid = await owner_with_own_library(app, more, names)
    await _facts(sid)
    async with get_sessionmaker()() as db:
        me = await db.scalar(text("SELECT id FROM users ORDER BY id LIMIT 1"))
        await db.execute(
            text(
                "UPDATE tracks SET cover_of = 'Writer ' || item_key"
                " WHERE item_key BETWEEN 3100 AND 3120"
            )
        )
        for band in range(8):
            for n in range((band + 1) * 8):
                await db.execute(
                    text(
                        "INSERT INTO listens (user_id, listened_at, source, artist_name,"
                        " track_name, artist_key, track_key) SELECT :me, :at, 'lastfm', a.title,"
                        " 'Song', a.name_key, 'song' FROM artists a WHERE a.title = :band"
                    ),
                    {
                        "me": me,
                        "at": dt.datetime(2015, 1 + band, 1, tzinfo=dt.UTC) + dt.timedelta(hours=n),
                        "band": f"Band {band}",
                    },
                )
        await db.commit()
    wanted = ["tracklist", "covers", "originals", "next_line", "longest", "history"]
    url = f"/api/libraries/{sid}/quiz"
    query = "&".join(f"newer={k}" for k in wanted)
    kinds = {k["kind"]: k["have"] for k in (await owner.get(f"{url}/kinds?{query}")).json()}
    assert kinds["tracklist"] == 4  # not the one with a gap
    assert kinds["originals"] == 16
    assert kinds["covers"] == kinds["cover"] and kinds["next_line"] == kinds["lyrics"]
    assert kinds["history"] >= 4

    async def asked(**body: object) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for _ in range(3):
            body = {"level": "hard", "newer": wanted} | body
            resp = await owner.post(url, json=body, headers=CSRF)
            assert resp.status_code == 201, resp.text
            out += resp.json()["questions"]
        return out

    alone = await asked()
    assert {"tracklist", "covers", "originals", "history"} <= {q["kind"] for q in alone}
    prompts = {q["prompt"] for q in alone if q["kind"] == "history"}
    assert prompts <= {
        "Who did you scrobble most in 2015?",
        "Who have you scrobbled most?",
        "Who did you scrobble first?",
        "Which track did you scrobble most in 2015?",
    }
    turns = await asked(players=["Sam", "Alex"], each=5)
    assert "history" not in {q["kind"] for q in turns}

    # A cover that's all but one colour isn't asked about by it, but its tracks still are.
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "INSERT INTO album_colours (library_id, item_key, thumb, plain, checked_at)"
                " SELECT library_id, item_key, thumb, 0.95, now() FROM albums"
                " WHERE title LIKE 'Record %' AND thumb IS NOT NULL"
            )
        )
        await db.commit()
    after = {k["kind"]: k["have"] for k in (await owner.get(f"{url}/kinds?{query}")).json()}
    assert after["tracklist"] == 4
    assert after["cover"] == after["covers"] == kinds["cover"] - 5


@pytest.mark.db
async def test_an_adaptive_game(app: FastAPI) -> None:
    """One question at a time, each by how it's going; the level carries on to the next game."""
    owner, sid = await owner_with_own_library(app, _more(), BANDS | ALBUMS)
    await _facts(sid)
    resp = await owner.post(f"/api/libraries/{sid}/quiz", json={"level": "adaptive"}, headers=CSRF)
    assert resp.status_code == 201, resp.text
    game = resp.json()
    assert game["count"] == 10 and len(game["questions"]) == 1
    assert game["skill"] == quiz.ADAPTIVE_START
    url = f"/api/quiz/{game['id']}/answers"
    level = quiz.ADAPTIVE_START
    kinds = [game["questions"][0]["kind"]]
    for i in range(10):
        async with get_sessionmaker()() as db:
            stored = await db.get(QuizGame, game["id"])
            assert stored is not None and len(stored.questions) == i + 1
            right = stored.questions[i]["answer"]
        # Right and quick, but every fifth wrong.
        choice = (right + 1) % 4 if i % 5 == 4 else right
        resp = await owner.post(
            url, json={"question": i, "choice": choice, "ms": 1000}, headers=CSRF
        )
        out = resp.json()
        level = quiz.next_level(level, choice == right, 1000)
        assert out["skill"] == pytest.approx(level)
        assert out["finished"] == (i == 9)
        assert (out["next"] is None) == (i == 9)
        if out["next"]:
            assert "answer" not in out["next"]
            kinds.append(out["next"]["kind"])
    assert all(a != b for a, b in itertools.pairwise(kinds))  # never one kind twice in a row
    async with get_sessionmaker()() as db:
        stored = await db.get(QuizGame, game["id"])
        assert stored is not None and stored.bank is None and stored.finished_at is not None
    board = (await owner.get("/api/quiz/leaderboard?level=adaptive")).json()
    assert board[0]["questions"] == 10 and board[0]["correct"] == 8

    again = await owner.post(f"/api/libraries/{sid}/quiz", json={"level": "adaptive"}, headers=CSRF)
    assert again.json()["skill"] == pytest.approx(level)


@pytest.mark.db
async def test_taking_turns_at_the_quiz(app: FastAPI) -> None:
    """Players take turns, each with their own questions and score; it counts as a party, not
    on the leaderboard."""
    owner, sid = await owner_with_own_library(app, _more(), BANDS | ALBUMS)
    await _facts(sid)
    start = f"/api/libraries/{sid}/quiz"
    for players in (["Sam"], ["Sam", "sam"], ["Sam", " "], [f"P{i}" for i in range(7)]):
        resp = await owner.post(start, json={"level": "easy", "players": players}, headers=CSRF)
        assert resp.status_code == 422, players

    resp = await owner.post(
        start, json={"level": "easy", "players": [" Sam ", "Alex"], "each": 3}, headers=CSRF
    )
    assert resp.status_code == 201, resp.text
    game = resp.json()
    assert game["players"] == ["Sam", "Alex"] and game["count"] == 6
    assert len(game["questions"]) == 6
    async with get_sessionmaker()() as db:
        stored = await db.get(QuizGame, game["id"])
        assert stored is not None
        answers = [q["answer"] for q in stored.questions]
    url = f"/api/quiz/{game['id']}/answers"
    for i, right in enumerate(answers):
        # Sam (the even ones) right and quick, Alex wrong.
        choice = right if i % 2 == 0 else (right + 1) % 4
        out = (
            await owner.post(url, json={"question": i, "choice": choice, "ms": 0}, headers=CSRF)
        ).json()
        assert out["scores"] == [200 * (i // 2 + 1), 0]
        assert out["finished"] == (i == 5)

    assert (await owner.get("/api/quiz/leaderboard")).json() == []
    [party] = (await owner.get("/api/parties")).json()
    assert party["game"] == "quiz" and party["level"] == "easy"
    assert party["players"] == ["Sam", "Alex"] and party["scores"] == [600, 0]

    # Adaptive: each player's level follows their own answers, and isn't the next game's.
    resp = await owner.post(
        start, json={"level": "adaptive", "players": ["Sam", "Alex"], "each": 2}, headers=CSRF
    )
    game = resp.json()
    assert game["skill"] is None and game["count"] == 4
    url = f"/api/quiz/{game['id']}/answers"
    for i in range(4):
        async with get_sessionmaker()() as db:
            stored = await db.get(QuizGame, game["id"])
            assert stored is not None
            right = stored.questions[i]["answer"]
        choice = right if i % 2 == 0 else (right + 1) % 4
        out = (
            await owner.post(url, json={"question": i, "choice": choice, "ms": 1000}, headers=CSRF)
        ).json()
        assert out["skill"] is None
    async with get_sessionmaker()() as db:
        stored = await db.get(QuizGame, game["id"])
        assert stored is not None and stored.finished_at is not None
        skills = [a["skill"] for a in stored.answers]
    sam = quiz.next_level(quiz.next_level(quiz.ADAPTIVE_START, True, 1000), True, 1000)
    alex = quiz.next_level(quiz.next_level(quiz.ADAPTIVE_START, False, 1000), False, 1000)
    assert skills[2] == pytest.approx(sam) and skills[3] == pytest.approx(alex)
    alone = await owner.post(start, json={"level": "adaptive"}, headers=CSRF)
    assert alone.json()["skill"] == quiz.ADAPTIVE_START
    assert len((await owner.get("/api/parties")).json()) == 2


@pytest.mark.db
async def test_offline_packs(app: FastAPI) -> None:
    """Games for the iPhone app to play offline: with their answers and the rules, marked
    here again when they come back, and counted like games played here."""
    owner, sid = await owner_with_own_library(app, _more(), BANDS | ALBUMS)
    await _facts(sid)
    packs = f"/api/libraries/{sid}/quiz/packs"
    resp = await owner.post(packs, json={"level": "hard", "games": 2}, headers=CSRF)
    assert resp.status_code == 201, resp.text
    pack = resp.json()
    assert len(pack["games"]) == 2 and pack["skill"] is None
    assert pack["rules"]["questions"] == 10 and pack["rules"]["seconds"] == 20
    first, second = pack["games"]
    assert len(first["questions"]) == 10
    assert all(0 <= q["answer"] < 4 for q in first["questions"])  # the phone marks them
    pictures = {q["picture"] for g in pack["games"] for q in g["questions"] if q["picture"]}
    assert pictures <= set(pack["pictures"])

    # Not played here, one answer at a time.
    url = f"/api/quiz/{first['id']}/answers"
    assert (
        await owner.post(url, json={"question": 0, "choice": 0, "ms": 1}, headers=CSRF)
    ).status_code == 409
    # Nor does it count before it's played.
    assert (await owner.get("/api/quiz/leaderboard")).json() == []

    # Back online: every answer at once, in order, marked again here.
    played = f"/api/quiz/{first['id']}/played"
    when = dt.datetime.now(dt.UTC) - dt.timedelta(hours=2)
    answers = [
        {"question": i, "choice": q["answer"] if i % 2 else (q["answer"] + 1) % 4, "ms": 0}
        for i, q in enumerate(first["questions"])
    ]
    shuffled = {"answers": answers[::-1], "finished_at": when.isoformat()}
    assert (await owner.post(played, json=shuffled, headers=CSRF)).status_code == 422
    friend = await signed_in(app, "friend", admin=owner)
    body = {"answers": answers, "finished_at": when.isoformat()}
    assert (await friend.post(played, json=body, headers=CSRF)).status_code == 404
    resp = await owner.post(played, json=body, headers=CSRF)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"score": 1000, "correct": 5, "skill": None}
    assert (await owner.post(played, json=body, headers=CSRF)).status_code == 409
    [row] = (await owner.get("/api/quiz/leaderboard")).json()
    assert row["games"] == 1 and row["points"] == 1000 and row["questions"] == 10
    assert dt.datetime.fromisoformat(row["last_played_at"]) < dt.datetime.now(dt.UTC)

    # Unplayed ones are kept a while, up to 30: more lets the oldest go.
    async with get_sessionmaker()() as db:
        kept = await db.get(QuizGame, second["id"])
        assert kept is not None and kept.finished_at is None and kept.kept_until is not None
    for _ in range(3):
        resp = await owner.post(packs, json={"level": "easy", "games": 10}, headers=CSRF)
        assert resp.status_code == 201, resp.text
    async with get_sessionmaker()() as db:
        assert await db.get(QuizGame, second["id"]) is None
        waiting = await db.scalar(text("SELECT count(*) FROM quiz_games WHERE finished_at IS NULL"))
        assert waiting == 30
    gone = f"/api/quiz/{second['id']}/played"
    assert (await owner.post(gone, json=body, headers=CSRF)).status_code == 404


@pytest.mark.db
async def test_an_adaptive_offline_pack(app: FastAPI) -> None:
    """An adaptive game offline: the phone picks from the bank by the rules, says which it
    asked, and its level carries on from the game before."""
    owner, sid = await owner_with_own_library(app, _more(), BANDS | ALBUMS)
    await _facts(sid)
    resp = await owner.post(
        f"/api/libraries/{sid}/quiz/packs", json={"level": "adaptive", "games": 1}, headers=CSRF
    )
    assert resp.status_code == 201, resp.text
    pack = resp.json()
    assert pack["skill"] == quiz.ADAPTIVE_START
    rules = pack["rules"]
    assert rules["adaptive_down"] == quiz.ADAPTIVE_DOWN and rules["kind_asked"] == quiz.KIND_ASKED
    [game] = pack["games"]
    bank = game["questions"]
    assert len(bank) >= 10

    # Played as the phone would: the nearest to its level each time, by the same rules.
    left = [{**q, "at": i} for i, q in enumerate(bank)]
    level, kinds, answers = 0.7, [], []
    for i in range(10):
        pick = left.pop(quiz.pick_next(left, level, kinds) or 0)
        right = i % 5 != 4
        choice = pick["answer"] if right else (pick["answer"] + 1) % 4
        answers.append({"question": pick["at"], "choice": choice, "ms": 1000})
        kinds.append(pick["kind"])
        level = quiz.next_level(level, right, 1000)
    body = {
        "answers": answers,
        "finished_at": dt.datetime.now(dt.UTC).isoformat(),
        "skill": 0.7,
    }
    resp = await owner.post(f"/api/quiz/{game['id']}/played", json=body, headers=CSRF)
    assert resp.status_code == 200, resp.text
    assert resp.json()["correct"] == 8 and resp.json()["skill"] == pytest.approx(level)
    async with get_sessionmaker()() as db:
        stored = await db.get(QuizGame, game["id"])
        assert stored is not None and stored.bank is None
        assert [q["prompt"] for q in stored.questions] == [
            bank[a["question"]]["prompt"] for a in answers
        ]
    # The next game, online or in a pack, starts where it ended.
    again = await owner.post(f"/api/libraries/{sid}/quiz", json={"level": "adaptive"}, headers=CSRF)
    assert again.json()["skill"] == pytest.approx(level)
