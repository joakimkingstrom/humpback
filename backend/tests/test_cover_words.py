"""Album covers with their words hidden, for the quiz (humpback.cover_words)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi import FastAPI
from PIL import Image, ImageDraw
from sqlalchemy import select

from humpback import cover_words
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Album, CoverWords
from humpback.tags import pictures
from tests.fakes import CSRF
from tests.own import owner_with_own_library
from tests.test_quiz import ALBUMS, BANDS, _facts, _more


def _cover(side: int = 400) -> bytes:
    """Red on the left, blue on the right."""
    image = Image.new("RGB", (side, side), (200, 30, 30))
    ImageDraw.Draw(image).rectangle((side // 2, 0, side, side), fill=(30, 30, 200))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=95)
    return out.getvalue()


def _at(data: bytes, x: float, y: float) -> tuple[int, ...]:
    with Image.open(io.BytesIO(data)) as image:
        found = image.convert("RGB").getpixel((int(x * image.width), int(y * image.height)))
    assert isinstance(found, tuple)
    return found


def test_the_words_go_under_black() -> None:
    hidden = cover_words.hide(_cover(), [[0, 0, 1, 0.2]])
    assert max(_at(hidden, 0.1, 0.1)) < 12 and max(_at(hidden, 0.9, 0.18)) < 12
    assert _at(hidden, 0.1, 0.5)[0] > 180 and _at(hidden, 0.9, 0.5)[2] > 180


def test_how_much_is_left_of_a_cover() -> None:
    hidden, plain = cover_words.measure(_cover(), [[0, 0, 1, 0.25]])
    assert hidden == pytest.approx(0.25, abs=0.03) and plain < 0.7
    # All that isn't blue is hidden: what's left is one colour.
    hidden, plain = cover_words.measure(_cover(), [[0, 0, 0.55, 1]])
    assert hidden > cover_words.MOST_HIDDEN and plain > 0.99
    assert cover_words.measure(_cover(), [[0, 0, 1, 1]]) == (1.0, 1.0)


@pytest.mark.db
async def test_the_analyser_is_asked_and_the_quiz_hides_the_words(
    app: FastAPI, tmp_path: Path
) -> None:
    owner, sid = await owner_with_own_library(app, _more(), BANDS | ALBUMS)
    await _facts(sid)
    settings = get_settings().model_copy(update={"sonic_db": tmp_path / "sonic.db"})
    folder = tmp_path / cover_words.FOLDER
    async with get_sessionmaker()() as db:
        # No folder: no analyser that knows how.
        assert await cover_words.ask(db, settings) == 0
        folder.mkdir()
        thumbs = {
            thumb.removeprefix(cover_words.OWN)
            for thumb in await db.scalars(
                select(Album.thumb).where(Album.release_type == "Album", Album.thumb.is_not(None))
            )
            if thumb
        }
        for name in thumbs:
            pictures.thumbnail(settings.data_dir, _cover(), name)
            pictures.keep_cover(settings.data_dir, _cover(), name)
        assert await cover_words.ask(db, settings) == len(thumbs) > 8
        assert {p.stem for p in folder.glob("*.npz")} == thumbs
        assert await cover_words.ask(db, settings) == 0  # (they're there already)
        with np.load(next(folder.glob("*.npz"))) as kept:
            assert kept["pixels"].shape == (600, 600, 3) and kept["pixels"].dtype == np.uint8

        # The analyser's answers: words on most, none on one, too much of one, and one it
        # couldn't look at.
        names = sorted(thumbs)
        for name in names:
            (folder / f"{name}.json").write_text(json.dumps({"boxes": [[0.1, 0.1, 0.9, 0.3]]}))
        clear, much, broken = names[:3]
        (folder / f"{clear}.json").write_text('{"boxes": []}')
        (folder / f"{much}.json").write_text('{"boxes": [[0, 0, 1, 0.8]]}')
        (folder / f"{broken}.json").write_text('{"boxes": null}')
        assert await cover_words.read(db, settings) == len(names)
        assert list(folder.iterdir()) == []
        assert await cover_words.ask(db, settings) == 0  # (each is looked at once)
        rows = {r.picture: r for r in await db.scalars(select(CoverWords))}
        assert rows[clear].boxes == [] and rows[broken].boxes is None
        assert rows[much].hidden > cover_words.MOST_HIDDEN

    url = f"/api/libraries/{sid}"
    seen: dict[str, str | None] = {}
    for _ in range(6):
        body = {"level": "hard", "newer": ["covers"]}
        resp = await owner.post(f"{url}/quiz", json=body, headers=CSRF)
        assert resp.status_code == 201, resp.text
        for q in resp.json()["questions"]:
            if q["kind"] == "cover":
                seen[q["picture"]] = q["whole"]
            elif q["kind"] == "covers":
                seen |= {c["picture"]: c["whole"] for c in q["choices"]}
            else:
                assert q["whole"] is None
    covered = {p: w for p, w in seen.items() if w is not None}
    assert covered
    for picture, whole in covered.items():
        assert picture == cover_words.covered_path(whole.removeprefix(cover_words.OWN))
    # The others show as they are: no words, or not known. Never the one all but hidden.
    assert {p for p, w in seen.items() if w is None} <= {f"/own/{clear}", f"/own/{broken}"}
    assert not {f"/own/{much}", cover_words.covered_path(much)} & set(seen)

    # The covered cover is a picture like any other, at the size asked for.
    for size in (128, 600):
        resp = await owner.get(f"{url}/image", params={"path": next(iter(covered)), "size": size})
        assert resp.status_code == 200 and resp.headers["content-type"] == "image/jpeg"
        assert max(_at(resp.content, 0.5, 0.2)) < 16
    # One whose words aren't known never comes as if they were hidden.
    path = cover_words.covered_path(broken)
    assert (await owner.get(f"{url}/image", params={"path": path})).status_code == 404
