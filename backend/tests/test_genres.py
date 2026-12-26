"""An artist's genres, from their tags and what the analyser hears (humpback.genres)."""

from __future__ import annotations

import pytest

from humpback.genres import broad, genres_of, says


@pytest.mark.parametrize(
    ("tag", "genres"),
    [
        ("Post-Rock", {"rock"}),
        ("Acid Rock", {"rock"}),
        ("New Wave of British Heavy Metal", {"metal"}),
        ("Pop, Rock", {"pop", "rock"}),
        ("Trip-Hop", {"electronic"}),
        ("West Coast Hip Hop", {"hiphop"}),
        ("Black Gospel", {"funk"}),
        ("Hard Bop", {"jazz"}),
        ("Neue Deutsche Härte", {"metal", "electronic"}),
        ("Original Score", {"soundtracks"}),
        ("Experimental", set()),
        ("17", set()),
    ],
)
def test_what_a_tag_says(tag: str, genres: set[str]) -> None:
    assert {genre for genre, _ in says(tag)} == genres


def test_the_tags_know_better_than_the_analyser() -> None:
    # Quiet and spacious: Ambient to the analyser, whatever it is.
    ambient = [["Electronic---Ambient", 0.6], ["Electronic---Experimental", 0.3]] * 5
    post_rock = [["Rock", "Post-Rock", "Ambient"], ["Post-Rock"]]
    assert genres_of(post_rock, ambient) == (("rock",), "Post-Rock")
    singer = [["Singer-Songwriter", "Indie Folk"], ["Folk", "Pop"]]
    assert genres_of(singer, ambient)[0][0] == "folk"
    # Rock and Pop are said of nearly anything: a tag that says more wins.
    assert genres_of([["Rock", "Pop", "Hip Hop"]], [])[0][0] == "hiphop"
    assert genres_of([["Rock", "Progressive Rock", "Pop"]] * 3, [])[0] == ("rock",)


def test_two_genres_when_they_are() -> None:
    assert genres_of([["Blues Rock"], ["Blues"], ["Rock"]], [])[0] == ("blues", "rock")
    # A tag spelled two ways is still one.
    assert genres_of([["EDM", "Edm", "Pop"]], []) == genres_of([["EDM", "Pop"]], [])
    # An album tagged for something else once doesn't make two.
    assert genres_of([["Heavy Metal"]] * 5 + [["Folk"]], [])[0] == ("metal",)


def test_with_no_tags_its_what_is_heard() -> None:
    heard = [["Rock---Doom Metal", 0.6], ["Rock---Stoner Rock", 0.1], ["Pop---Indie Pop", 0.2]]
    assert genres_of([], heard) == (("metal",), "Doom Metal")
    assert genres_of([["17"]], [["Funk / Soul---Soul", 0.4]]) == (("funk",), "Soul")
    assert genres_of([], [["Reggae---Dub", 0.9]]) == (("reggae",), "Dub")
    assert genres_of([], []) == (("other",), None)
    assert genres_of([], [["broken"], None]) == (("other",), None)


def test_the_soniverses_genres() -> None:
    assert [broad(g) for g in ("metal", "blues", "reggae", "pop")] == [
        "rock",
        "funk",
        "other",
        "pop",
    ]
