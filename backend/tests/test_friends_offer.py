"""What a paired server has on offer, kind by kind (humpback.federation.friends_offer), and
switching every kind at once."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from humpback.federation import friends, friends_offer, friends_pictures
from tests.fakes import CSRF, FakePlex
from tests.test_federation import URL
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_shared_libraries import _get, _pair

pytestmark = pytest.mark.db


async def test_what_is_on_offer_goes_by_what_is_given(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)

    # A header picture and a round one are two pictures; a logo is the header's.
    async def given(*_args: Any) -> dict[str, Any]:
        return {
            "pictures/a": {"background": {"id": "1"}, "round": {"id": "2"}},
            "pictures/b": {"logo": {"id": "3"}},
            "pictures/c": {"round": {"id": "4"}},
        }

    monkeypatch.setattr(friends_pictures, "_given", given)
    said = (await _get(away, "/federation/offer")).json()
    assert set(said) == set(friends_offer.OFFERED)
    assert said["pictures"] == 4
    assert all(isinstance(said[kind], int) for kind in friends.KINDS)
    # Who has an account here only once that server may see them.
    assert said["people"] is None
    shown = await owner.patch(f"{URL}/pairings/{peer}", json={"shows_people": True}, headers=CSRF)
    assert shown.status_code == 200
    assert (await _get(away, "/federation/offer")).json()["people"] >= 1

    # What isn't given to it isn't on offer.
    turned = await owner.put(
        f"{URL}/pairings/{peer}/exchange/pictures", json={"give": False}, headers=CSRF
    )
    assert turned.status_code == 200
    assert (await _get(away, "/federation/offer")).json()["pictures"] is None


def test_an_offer_is_read_strictly() -> None:
    assert friends_offer.read({"analysis": 5, "said": None, "texts": "9", "dials": True}) == {
        "analysis": 5,
        "said": None,
    }
    assert friends_offer.read({"gigs": -3, "pictures": 10**12}) == {"gigs": 0, "pictures": 10**9}
    assert friends_offer.read({"people": 3, "strangers": 4}) == {"people": 3}
    with pytest.raises(ValueError):
        friends_offer.read(["analysis"])


async def test_what_it_has_on_offer_is_kept_and_every_kind_switched_at_once(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    (shown,) = (await owner.get(URL)).json()["peers"]
    assert shown["offer"] is None  # (not asked yet)
    assert (await owner.post(f"{URL}/pairings/{peer}/hello", headers=CSRF)).json()["ok"]
    (shown,) = (await owner.get(URL)).json()["peers"]
    assert shown["offer"] == away.offer

    # Every kind taken, none given; then nothing at all.
    both = await owner.put(
        f"{URL}/pairings/{peer}/exchange", json={"take": True, "give": False}, headers=CSRF
    )
    assert both.status_code == 200
    assert {(k["take"], k["give"]) for k in both.json()["exchange"]} == {(True, False)}
    none = await owner.put(
        f"{URL}/pairings/{peer}/exchange", json={"take": False, "give": False}, headers=CSRF
    )
    assert {(k["take"], k["give"]) for k in none.json()["exchange"]} == {(False, False)}
    assert none.json()["shows_people"] is not True  # (its own switch)
