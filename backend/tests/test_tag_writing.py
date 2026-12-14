"""Writing what the library knows into the files by itself (humpback.tags.writing)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from fastapi import FastAPI
from mutagen.flac import FLAC
from sqlalchemy import select, update

from humpback.db import get_sessionmaker
from humpback.db.models import Album, ItemTag, Tag, User, UserItemState
from humpback.tags import writing
from tests.fakes import CSRF
from tests.own import owner_with_files
from tests.test_files import OK_COMPUTER, make_audio, music, tag_flac  # noqa: F401


def test_on_a_schedule_at_the_hour_chosen_in_its_time_zone() -> None:
    chosen = writing.DEFAULT | {
        "when": "schedule",
        "every": "week",
        "weekday": 0,
        "hour": 3,
        "tz": "Europe/Stockholm",
    }
    monday = dt.datetime(2026, 12, 14, 2, 10, tzinfo=dt.UTC)  # 03:10 in Stockholm
    assert writing.due(chosen, monday, None)
    assert not writing.due(chosen, monday, monday - dt.timedelta(minutes=50))  # (done already)
    assert writing.due(chosen, monday, monday - dt.timedelta(days=7))
    assert not writing.due(chosen, monday + dt.timedelta(hours=1), None)
    assert not writing.due(chosen, monday + dt.timedelta(days=1), None)  # a Tuesday
    assert writing.due(chosen | {"every": "day"}, monday + dt.timedelta(days=1), None)
    assert not writing.due(chosen | {"when": "after"}, monday, None)


@pytest.mark.db
async def test_writing_what_the_library_knows(app: FastAPI, music: Path) -> None:  # noqa: F811
    from humpback.worker import apply_tag_changes, write_known_tags

    owner, sid = await owner_with_files(app, music)
    base = f"/api/libraries/{sid}/files"

    got = (await owner.get(f"{base}/writing")).json()
    assert got["when"] == "demand" and got["last"] is None and got["tag_editing"] is False
    # (Nothing's written while changing files isn't allowed.)
    assert (await owner.post(f"{base}/writing/now", headers=CSRF)).status_code == 403
    await owner.put(f"{base}/settings", json={"tag_editing": True}, headers=CSRF)
    assert got["fields"]["genre"] == "fill" and "rating" not in got["fields"]
    # What says which track a file is is never written by itself.
    assert "title" not in got["can"] and "musicbrainz_albumid" not in got["can"]
    for wrong in (
        {"fields": {"title": "fill"}},
        {"tz": "Nowhere/Special"},
        {"hour": 24},
    ):
        assert (await owner.put(f"{base}/writing", json=wrong, headers=CSRF)).status_code == 422

    put = await owner.put(
        f"{base}/writing",
        json={
            "when": "after",
            "fields": {"genre": "overwrite", "label": "fill", "rating": "fill"},
            "tz": "Europe/Stockholm",
        },
        headers=CSRF,
    )
    assert put.status_code == 200, put.text
    assert put.json()["when"] == "after"
    assert put.json()["fields"] == {"genre": "overwrite", "label": "fill", "rating": "fill"}

    # What's been taken in (a label, another genre), and the owner's rating of a track.
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Album)
            .where(Album.library_id == sid, Album.item_key == 200)
            .values(studio="Parlophone")
        )
        tag = Tag(library_id=sid, kind="genre", name="Alternative")
        db.add(tag)
        await db.flush()
        db.add(ItemTag(library_id=sid, item_key=200, tag_id=tag.id))
        user_id = await db.scalar(select(User.id).order_by(User.id).limit(1))
        await db.execute(
            update(UserItemState)
            .where(UserItemState.library_id == sid, UserItemState.item_key == 300)
            .values(user_rating=8.0)
        )
        await db.commit()

    # Not by itself on a schedule (it's "after"); asked for, it's one edit in the history.
    await write_known_tags.func(reason="schedule")
    assert (await owner.get(f"{base}/changes", params={"everything": True})).json() == []
    assert (await owner.post(f"{base}/writing/now", headers=CSRF)).json() == {"queued": True}
    await write_known_tags.func(reason="asked", user_id=user_id)
    [written] = (await owner.get(f"{base}/changes", params={"everything": True})).json()
    assert written["description"] == "Written from the library: genres, labels, ratings (2 files)"
    assert written["total"] == 5  # genres and labels of both, one rating
    await apply_tag_changes.func(set_id=written["id"])
    flac = FLAC(music / "300.flac")
    assert sorted(flac["genre"]) == ["Alternative", "Rock"]
    assert flac["label"] == ["Parlophone"] and flac["rating"] == ["80"]
    last = (await owner.get(f"{base}/writing")).json()["last"]
    assert (last["set_id"], last["changes"]) == (written["id"], 5)

    # Written already: nothing more, after a scan as when asked.
    await write_known_tags.func(reason="after")
    assert len((await owner.get(f"{base}/changes", params={"everything": True})).json()) == 1
    assert (await owner.get(f"{base}/writing")).json()["last"]["changes"] == 0
