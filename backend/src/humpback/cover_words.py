"""Album covers with their words hidden, for the quiz: a cover that says whose it is gives the
answer away.

The analyser finds the words (humpback_sonic.covers), as it has what runs such models. The worker
puts covers for it in `covers/` beside its results, as plain pixels, reads what it found, and
keeps that here (`cover_words`) by the picture itself, so two editions with one cover are looked
at once, and a new cover is a new picture. Without an analyser, covers show as they are.

A covered picture isn't kept: it's drawn when it's asked for, at a path of its own
(`/own/covered/<sha1>`, as the cover's is `/own/<sha1>`), so whatever shows a cover can show
this too: the web and iPhone apps, a Chromecast, an offline game."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import logging
import os
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import work_pool
from humpback.config import Settings
from humpback.cover_colours import THUMB, plain_share
from humpback.db.models import Album, CoverWords
from humpback.tags.pictures import cover_path

log = logging.getLogger(__name__)

FOLDER = "covers"  # beside the analyser's results; the analyser makes it, when it knows how
SIDE = 600  # px, as the analyser wants them
WAITING = 100  # at most this many covers there at once (about half a megabyte each)
# More of a cover hidden than this, and there's too little left to know it by (London Calling is
# 0.51, and fine).
MOST_HIDDEN = 0.55

Boxes = Sequence[Sequence[float]]  # left, top, right, bottom: 0 to 1 of the cover's sides
OWN = "/own/"
COVERED = re.compile(r"^/own/covered/([0-9a-f]{40})$")
_NAME = re.compile(r"^[0-9a-f]{40}$")


def covered_path(digest: str) -> str:
    return f"{OWN}covered/{digest}"


def hide(data: bytes, boxes: Boxes) -> bytes:
    """A cover with its words under plain black."""
    with Image.open(io.BytesIO(data)) as source:
        image = source.convert("RGB")
    _black(image, boxes)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def _black(image: Image.Image, boxes: Boxes) -> None:
    draw = ImageDraw.Draw(image)
    for left, top, right, bottom in boxes:
        draw.rectangle(
            (left * image.width, top * image.height, right * image.width, bottom * image.height),
            fill="black",
        )


def measure(data: bytes, boxes: Boxes) -> tuple[float, float]:
    """How much of a cover its boxes hide, and how much of what's left is about one colour (0 to
    1 each)."""
    with Image.open(io.BytesIO(data)) as source:
        image = source.convert("RGB").resize((THUMB, THUMB), Image.Resampling.BOX)
    over = Image.new("RGB", image.size, "white")
    _black(over, boxes)
    shown = np.asarray(over.convert("L")) > 0
    hidden = 1 - float(shown.mean())
    return hidden, plain_share(image, shown) if shown.any() else 1.0


def _pixels(path: Path) -> np.ndarray:
    with Image.open(path) as source:
        source.draft("RGB", (SIDE, SIDE))
        image = source.convert("RGB").resize((SIDE, SIDE), Image.Resampling.LANCZOS)
    return np.asarray(image)


def _put(folder: Path, digest: str, picture: Path) -> None:
    partial = folder / f"{digest}.part"
    with partial.open("wb") as out:
        np.savez_compressed(out, pixels=_pixels(picture))
    os.replace(partial, folder / f"{digest}.npz")


def _found(path: Path) -> list[list[float]] | None:
    """The boxes in one of the analyser's answers. None: it couldn't look, or it makes no
    sense."""
    try:
        boxes = json.loads(path.read_text())["boxes"]
        if boxes is None:
            return None
        fair = [[min(1.0, max(0.0, float(v))) for v in box] for box in boxes]
    except OSError, ValueError, TypeError, KeyError:
        return None
    return fair if all(len(b) == 4 and b[0] < b[2] and b[1] < b[3] for b in fair) else None


def _look(data_dir: Path, digest: str, answer: Path) -> tuple[Boxes | None, float, float]:
    boxes = _found(answer)
    picture = cover_path(data_dir, digest, SIDE)
    if boxes is None or picture is None:
        return None, 0.0, 0.0
    try:
        hidden, plain = measure(picture.read_bytes(), boxes)
    except Exception:  # Pillow raises many kinds for broken images
        return None, 0.0, 0.0
    return boxes, round(hidden, 3), round(plain, 3)


async def _keep(db: AsyncSession, rows: Iterable[tuple[str, Boxes | None, float, float]]) -> None:
    now = dt.datetime.now(dt.UTC)
    values = [
        {"picture": p, "boxes": b, "hidden": h, "plain": s, "checked_at": now}
        for p, b, h, s in rows
    ]
    if values:
        await db.execute(insert(CoverWords).values(values).on_conflict_do_nothing())
        await db.commit()


async def read(db: AsyncSession, settings: Settings) -> int:
    """Keep what the analyser found, and take away the files it's done with."""
    folder = settings.sonic_db.parent / FOLDER
    answers = [
        p
        for p in await asyncio.to_thread(lambda: sorted(folder.glob("*.json")))
        if _NAME.match(p.stem)
    ]
    rows = []
    for path in answers:
        boxes, hidden, plain = await work_pool.quick(_look, settings.data_dir, path.stem, path)
        rows.append((path.stem, boxes, hidden, plain))
    await _keep(db, rows)
    for path in answers:
        for done in (path.with_suffix(".npz"), path):
            await asyncio.to_thread(done.unlink, missing_ok=True)
    return len(answers)


async def ask(db: AsyncSession, settings: Settings) -> int:
    """Put covers not looked at yet where the analyser finds them: studio albums', the most
    popular first."""
    folder = settings.sonic_db.parent / FOLDER
    if not await asyncio.to_thread(folder.is_dir):
        return 0  # (no analyser, or one from before it knew how)
    there = {p.stem for p in await asyncio.to_thread(lambda: list(folder.glob("*.npz")))}
    room = WAITING - len(there)
    if room <= 0:
        return 0
    digest = func.substr(Album.thumb, len(OWN) + 1)
    todo = await db.scalars(
        select(digest)
        .where(
            Album.release_type == "Album",
            Album.thumb.regexp_match("^/own/[0-9a-f]{40}$"),
            digest.not_in(there),
            digest.not_in(select(CoverWords.picture)),
        )
        .group_by(digest)
        .order_by(func.max(Album.score).desc().nulls_last(), digest)
        .limit(room)
    )
    asked = 0
    unreadable: list[tuple[str, Boxes | None, float, float]] = []
    for name in list(todo):
        picture = cover_path(settings.data_dir, name, SIDE)
        try:
            if picture is None:
                raise FileNotFoundError(name)
            await work_pool.quick(_put, folder, name, picture)
            asked += 1
        except Exception as exc:  # (Pillow raises many kinds for broken images)
            if not await asyncio.to_thread(os.access, folder, os.W_OK):
                log.warning("the analyser's covers folder can't be written to")
                break
            log.info("the cover %s couldn't be read: %s", name, exc)
            unreadable.append((name, None, 0.0, 0.0))  # (not asked about again and again)
    await _keep(db, unreadable)
    await db.commit()
    return asked


async def covered(db: AsyncSession, digest: str) -> Boxes | None:
    """The boxes over a picture's words. None: it hasn't been looked at."""
    return await db.scalar(select(CoverWords.boxes).where(CoverWords.picture == digest))
