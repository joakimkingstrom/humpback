"""Writing what the library knows into the files by itself (humpback.tags.writing)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from fastapi import FastAPI
from mutagen.flac import FLAC
from sqlalchemy import select, text, update

from humpback.db import get_sessionmaker
from humpback.db.models import Album, ItemTag, MediaFile, Tag, User, UserItemState
from humpback.tags import writing
from humpback.tags.read import READER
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

    # A tag that reads differently after it's written: not written again and again by itself,
    # and the admins are told. Asked for, it's tried again.
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "UPDATE media_files SET tags = tags - 'label',"
                " all_tags = all_tags #- '{known,label}'"
                " WHERE library_id = :sid AND path = '300.flac'"
            ),
            {"sid": sid},
        )
        await db.commit()
    for _ in range(3):
        await write_known_tags.func(reason="after")
    assert len((await owner.get(f"{base}/changes", params={"everything": True})).json()) == 1
    told = [n for n in (await owner.get("/api/notifications")).json()["items"] if n["instance"]]
    assert [(n["level"], n["title"], n["resolved_at"]) for n in told] == [
        ("warning", "Some tags don't stay written", None)
    ]
    assert told[0]["detail"].startswith("1 tag in 1 file read differently")
    assert "300.flac (labels)" in told[0]["detail"]
    await write_known_tags.func(reason="asked", user_id=user_id)
    again = (await owner.get(f"{base}/changes", params={"everything": True})).json()
    assert len(again) == 2 and again[0]["total"] == 1


async def test_the_chosen_cover_written_into_the_files(app: FastAPI, music: Path) -> None:  # noqa: F811
    """A cover chosen here goes into the album's files when the chosen covers are switched
    on: into files without one (or over another, overwriting), and only once."""
    import io

    from PIL import Image

    from humpback import own_pictures
    from humpback.config import get_settings
    from humpback.tags.pictures import embedded
    from humpback.worker import apply_tag_changes, write_known_tags

    owner, sid = await owner_with_files(app, music)
    base = f"/api/libraries/{sid}/files"
    await owner.put(f"{base}/settings", json={"tag_editing": True}, headers=CSRF)
    got = (await owner.get(f"{base}/writing")).json()
    assert "picture" in got["can"] and "picture" not in got["fields"]  # (off until chosen)
    put = await owner.put(f"{base}/writing", json={"fields": {"picture": "fill"}}, headers=CSRF)
    assert put.status_code == 200, put.text

    picture = io.BytesIO()
    Image.new("RGB", (1600, 1600), "teal").save(picture, "JPEG")
    async with get_sessionmaker()() as db:
        album = await db.scalar(select(Album).where(Album.library_id == sid, Album.item_key == 200))
        assert album is not None
        await own_pictures.choose(db, get_settings().data_dir, album, picture.getvalue())
        user_id = await db.scalar(select(User.id).order_by(User.id).limit(1))
        await db.commit()

    # Files read quickly (tags alone) say nothing of their covers yet: left alone until the
    # full read, which says they have none.
    await write_known_tags.func(reason="asked", user_id=user_id)
    assert (await owner.get(f"{base}/changes", params={"everything": True})).json() == []
    async with get_sessionmaker()() as db:
        await db.execute(update(MediaFile).values(reader=READER))
        await db.commit()

    await write_known_tags.func(reason="asked", user_id=user_id)
    [written] = (await owner.get(f"{base}/changes", params={"everything": True})).json()
    assert written["description"].startswith("Written from the library: chosen covers (")
    assert written["changes"][0]["new_value"] == "the cover chosen here"
    await apply_tag_changes.func(set_id=written["id"])
    found = embedded(music / "300.flac")
    assert found is not None
    with Image.open(io.BytesIO(found[0])) as cover:
        assert cover.size == (1000, 1000)  # (as embedded covers are, for most players)

    # In the files already: nothing more to write.
    await write_known_tags.func(reason="asked", user_id=user_id)
    assert len((await owner.get(f"{base}/changes", params={"everything": True})).json()) == 1
