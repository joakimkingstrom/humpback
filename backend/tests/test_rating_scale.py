"""How each person rates: half stars, whole stars, or likes and dislikes (humpback.ratings.scale),
and what reads a rating as loved or disliked following it."""

from __future__ import annotations

from humpback.player.moar import nearest_the_spot
from humpback.playlists.builder import Song, weights
from humpback.playlists.definition import Dials
from humpback.ratings import scale
from humpback.ratings.scale import RatingScale


def test_the_way_someone_rates_from_their_preferences() -> None:
    assert scale.of(None) == RatingScale("half", 6.0)
    assert scale.of({"ratings": {"scale": "thumbs", "like": 8}}) == RatingScale("thumbs", 8.0)
    # (Anything else: the default.)
    assert scale.of({"ratings": {"scale": "hearts", "like": 7}}) == RatingScale("half", 6.0)


def test_stars_lean_by_how_many_likes_by_which_way() -> None:
    stars, thumbs = RatingScale(), RatingScale("thumbs", 6.0)
    assert [stars.lean(r) for r in (None, 0, 5, 6, 10)] == [0.0, -1.0, 0.0, 0.2, 1.0]
    assert [thumbs.lean(r) for r in (None, 2, 5, 6, 10)] == [0.0, -1.0, -1.0, 1.0, 1.0]
    assert stars.share(7) == 0.7 and thumbs.share(6) == 1.0
    assert (stars.loved_at(9), stars.disliked_at(4)) == (9, 4)
    assert (thumbs.loved_at(9), thumbs.disliked_at(4)) == (6, 5)
    assert (stars.star, stars.starred_at) == (10.0, 10.0)
    assert (RatingScale("thumbs", 8.0).star, RatingScale("thumbs", 8.0).starred_at) == (8.0, 6.0)


def _song(key: int, rating: float | None, liking: float | None = None) -> Song:
    return Song(item_key=key, title=str(key), artist_key=1, artist="A", album=None, thumb=None,
                duration_ms=None, popularity=0, rating=rating, liking=liking)  # fmt: skip


def test_the_rating_dial_leans_to_a_like_as_to_five_stars() -> None:
    thumbs = RatingScale("thumbs", 6.0)
    liked, five = _song(1, 6.0, thumbs.lean(6.0)), _song(2, 10.0)
    favourites = Dials(rating=2)
    assert weights([liked], favourites) == weights([five], favourites)
    # (Three stars, as stars: hardly a lean at all.)
    assert weights([_song(3, 6.0)], favourites) < weights([five], favourites)


def test_moar_places_a_like_with_the_favourites() -> None:
    # The least popular, liked: halfway, with the popularity rank; as three stars, nearer the
    # deep cuts.
    songs = [(1, 1, 6.0), (2, 5, None), (3, 10, None)]
    assert nearest_the_spot(songs, 0.5, RatingScale("thumbs", 6.0))[0] == 1
    assert nearest_the_spot(songs, 0.5)[0] == 2
