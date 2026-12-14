"""The tag editor's folders and selections (Library → Edit → Tags)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from humpback.db import get_sessionmaker
from humpback.db.models import MediaFile
from tests.fakes import CSRF
from tests.own import owner_with_files
from tests.test_files import OK_COMPUTER, make_audio, music, tag_flac  # noqa: F401


@pytest.mark.db
async def test_folders_selections_and_every_tag(app: FastAPI, music: Path) -> None:  # noqa: F811
    from humpback.worker import read_every_tag

    make_audio(music / "extra" / "deeper" / "b_side.flac")
    tag_flac(music / "extra" / "deeper" / "b_side.flac", title="B-side", mood="Calm")
    owner, sid = await owner_with_files(app, music)
    base = f"/api/libraries/{sid}/files/editor"

    # The music folders, then what's in one: its folders (with every file below them), and
    # the files in it itself.
    top = (await owner.get(f"{base}/folders")).json()
    [root] = top["folders"]
    assert root["path"] == "" and root["files"] >= 5
    inside = (await owner.get(f"{base}/folders", params={"folder_id": root["folder_id"]})).json()
    assert [(f["name"], f["files"]) for f in inside["folders"]] == [("extra", 2)]
    assert inside["files"] >= 3
    extra = (
        await owner.get(f"{base}/folders", params={"folder_id": root["folder_id"], "path": "extra"})
    ).json()
    assert [(f["name"], f["path"]) for f in extra["folders"]] == [("deeper", "extra/deeper")]
    assert extra["files"] == 1
    gone = await owner.get(f"{base}/folders", params={"folder_id": 999_999})
    assert gone.status_code == 404

    async def chosen(**body: object) -> dict[str, object]:
        got = await owner.post(f"{base}/selection", json=body, headers=CSRF)
        assert got.status_code == 200, got.text
        out: dict[str, object] = got.json()
        return out

    # A folder with those inside it, or only its own; an album; files by id.
    deep = await chosen(folders=[{"folder_id": root["folder_id"], "path": "extra"}])
    assert [f["path"] for f in deep["files"]] == ["extra/deeper/b_side.flac", "extra/demo.mp3"]
    b_side = deep["files"][0]
    assert b_side["complete"] is True and b_side["family"] == "vorbis"
    assert b_side["known"]["title"] == ["B-side"] and b_side["known"]["mood"] == ["Calm"]
    shallow = await chosen(
        folders=[{"folder_id": root["folder_id"], "path": "extra", "deep": False}]
    )
    assert [f["path"] for f in shallow["files"]] == ["extra/demo.mp3"]
    album = await chosen(album_keys=[200])
    assert sorted(f["path"] for f in album["files"]) == ["300.flac", "301.flac"]
    track = await chosen(track_keys=[album["files"][0]["item_key"]])
    assert [f["path"] for f in track["files"]] == [album["files"][0]["path"]]
    assert (await owner.post(f"{base}/selection", json={}, headers=CSRF)).status_code == 400

    # Files read before every tag was kept: the scan's fields, and every tag once read.
    ids = [f["file_id"] for f in album["files"]]
    async with get_sessionmaker()() as db:
        await db.execute(update(MediaFile).where(MediaFile.id.in_(ids)).values(all_tags=None))
        await db.commit()
    before = await chosen(file_ids=ids)
    assert before["unread"] == 2
    first = before["files"][0]
    assert first["complete"] is False and first["known"]["title"] == ["Paranoid Android"]
    asked = await owner.post(f"{base}/read", json={"file_ids": ids}, headers=CSRF)
    assert asked.json() == {"queued": 2}
    await read_every_tag.func(library_id=sid, file_ids=ids)
    after = await chosen(file_ids=ids)
    assert after["unread"] == 0 and all(f["complete"] for f in after["files"])
    assert (await owner.post(f"{base}/read", json={"file_ids": ids}, headers=CSRF)).json() == {
        "queued": 0
    }


@pytest.mark.db
async def test_filling_in_what_the_library_knows(app: FastAPI, music: Path) -> None:  # noqa: F811
    from sqlalchemy import select

    from humpback.db.models import Album, ItemTag, Tag, Track, User, UserItemState

    owner, sid = await owner_with_files(app, music)
    base = f"/api/libraries/{sid}/files/editor"
    # What's been taken in on top of the tags (a label, a genre, a release type, whose song
    # one is), and the owner's rating of a track.
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Album)
            .where(Album.library_id == sid, Album.item_key == 200)
            .values(studio="Parlophone", release_type="Album")
        )
        await db.execute(
            update(Track)
            .where(Track.library_id == sid, Track.item_key == 301)
            .values(cover_of="Someone Else")
        )
        tag = Tag(library_id=sid, kind="genre", name="Alternative")
        db.add(tag)
        await db.flush()
        rock = await db.scalar(
            select(Tag.id).where(Tag.library_id == sid, Tag.kind == "genre", Tag.name == "Rock")
        )
        assert rock is not None
        db.add(ItemTag(library_id=sid, item_key=200, tag_id=tag.id))
        user_id = await db.scalar(select(User.id).order_by(User.id).limit(1))
        assert user_id is not None
        await db.execute(
            update(UserItemState)
            .where(
                UserItemState.user_id == user_id,
                UserItemState.library_id == sid,
                UserItemState.item_key == 300,
            )
            .values(user_rating=8.0)
        )
        await db.commit()

    got = await owner.post(f"{base}/fill", json={"album_keys": [200]}, headers=CSRF)
    assert got.status_code == 200, got.text
    out = got.json()
    assert "title" in out["identity"] and "label" not in out["identity"]
    paths = {
        f["file_id"]: f["path"]
        for f in (
            await owner.post(f"{base}/selection", json={"album_keys": [200]}, headers=CSRF)
        ).json()["files"]
    }
    offered = {paths[f["file_id"]]: f["values"] for f in out["files"]}
    # Only what the files don't say already: "2/12" is track 2, the date is the album's, and
    # "Album" (what an album is when nothing has said) isn't offered.
    assert offered == {
        "300.flac": {"genre": ["Alternative", "Rock"], "label": "Parlophone", "rating": "80"},
        "301.flac": {
            "genre": ["Alternative", "Rock"],
            "label": "Parlophone",
            "originalartist": "Someone Else",
        },
    }
