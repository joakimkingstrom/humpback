"""Themes: what a theme file may hold, checked against the same examples as the frontend."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from humpback.api.schemas import Preferences, ThemeDefinition, contrast
from tests.fakes import CSRF, FakePlex, sign_in

THEMES = Path(__file__).parents[2] / "frontend" / "src" / "themes"
GOOD = sorted([THEMES / "pop.json", *(THEMES / "examples" / "good").glob("*.json")])
BAD = sorted((THEMES / "examples" / "bad").glob("*.json"))


def load(path: Path) -> object:
    return json.loads(path.read_text())


@pytest.mark.parametrize("path", GOOD, ids=lambda p: p.name)
def test_the_good_examples_pass(path: Path) -> None:
    ThemeDefinition.model_validate(load(path))


@pytest.mark.parametrize("path", BAD, ids=lambda p: p.name)
def test_the_bad_examples_are_turned_down(path: Path) -> None:
    with pytest.raises(ValidationError):
        ThemeDefinition.model_validate(load(path))


def test_there_are_examples_of_each() -> None:
    assert len(GOOD) >= 3
    assert len(BAD) >= 10


def test_contrast() -> None:
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    assert contrast("#777777", "#777777") == pytest.approx(1)


def test_own_themes_on_the_account() -> None:
    mine = load(THEMES / "examples" / "good" / "newsprint.json")
    assert isinstance(mine, dict)
    prefs = Preferences.model_validate({"themes": [mine], "style": "newsprint"})
    assert prefs.themes[0].name == "Newsprint"
    with pytest.raises(ValidationError, match="same id"):
        Preferences.model_validate({"themes": [mine, mine]})
    with pytest.raises(ValidationError, match="the app's own"):
        Preferences.model_validate({"themes": [{**mine, "id": "pop"}]})
    # (One from before the app had its own by that name makes way for it; the rest stay.)
    kept = Preferences.model_validate({"themes": [{**mine, "id": "chart"}, mine]})
    assert [t.id for t in kept.themes] == ["newsprint"]
    with pytest.raises(ValidationError):
        Preferences.model_validate({"themes": [{**mine, "id": f"t{i}"} for i in range(11)]})
    with pytest.raises(ValidationError):
        Preferences.model_validate({"style": "Pop; drop"})


@pytest.mark.db
async def test_a_theme_is_kept_on_the_account(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    mine = load(THEMES / "examples" / "good" / "minimal.json")
    saved = await owner.put(
        "/api/auth/me/preferences", json={"themes": [mine], "style": "square"}, headers=CSRF
    )
    assert saved.status_code == 200
    assert saved.json()["preferences"]["themes"][0]["id"] == "square"
    assert saved.json()["preferences"]["style"] == "square"
    bad = load(THEMES / "examples" / "bad" / "unknown-field.json")
    turned_down = await owner.put("/api/auth/me/preferences", json={"themes": [bad]}, headers=CSRF)
    assert turned_down.status_code == 422
    me = (await owner.get("/api/auth/me")).json()
    assert [t["id"] for t in me["preferences"]["themes"]] == ["square"]
