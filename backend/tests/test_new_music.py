"""Settings → New music: logos, covers and lyrics for artists and albums new in Plex, started
after a sync."""

from __future__ import annotations

import datetime as dt

import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from humpback import new_music
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import set_fanart_api_key
from humpback.db.models import Album, Artist, ArtworkJob, FileScan, Library, Notification, User
from humpback.notifications import Problem, raise_problem
from tests.fakes import CSRF, FakePlex
from tests.own import connection, owner_with_own_library, signed_in

pytestmark = pytest.mark.db


async def test_new_music_gets_logos_covers_and_lyrics(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/new-music"
    off = (await owner.get(url)).json()
    assert (off["logos"], off["covers"], off["lyrics"], off["since"]) == (False, False, False, None)
    assert (off["fanart_ready"], off["folder_ready"], off["tag_editing"]) == (False, True, False)

    async with get_sessionmaker()() as db:
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.execute(update(Library).values(local_path_prefix="/music", tag_editing=True))
        await db.commit()
    body = {
        "logos": True, "covers": True, "lyrics": True,
        "lyrics_write": {"sidecar": True, "embedded": False},
    }  # fmt: skip
    on = (await owner.put(url, json=body, headers=CSRF)).json()
    assert on["since"] is not None and on["fanart_ready"] and on["folder_ready"]
    since = dt.datetime.fromisoformat(on["since"])

    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Library.id))
        assert library_id is not None
        # What was in the library already isn't new.
        assert await new_music.act(db, get_settings(), library_id) == {}
        # The library gains an album (and its artist).
        later = since + dt.timedelta(minutes=5)
        await db.execute(update(Album).where(Album.item_key == 200).values(first_seen_at=later))
        await db.execute(update(Artist).where(Artist.item_key == 100).values(first_seen_at=later))
        await db.commit()

        done = await new_music.act(db, get_settings(), library_id)
        assert done == {"artists": 1, "albums": 1, "fanart": 1, "covers": 1, "lyrics": 1}
        jobs = {j.kind: j.params for j in await db.scalars(select(ArtworkJob))}
        assert jobs["fanart"] == {"item_keys": [100]}
        assert jobs["covers"]["item_keys"] == [200]
        lookup = await db.scalar(select(FileScan).where(FileScan.kind == "lyrics"))
        assert lookup is not None
        assert (lookup.params["albums"], lookup.params["mode"]) == ([200], "new")
        assert lookup.params["write"]["sidecar"] is True  # tag editing is on
        note = await db.scalar(select(Notification).where(Notification.key.like("new-music:%")))
        assert note is not None
        assert note.title == "New in your library: 1 album and 1 new artist"
        assert note.detail == "Radiohead · OK Computer. Getting logos, best covers, and lyrics."
        assert note.link == "/settings/about/jobs"
        # Done once: the next sync finds nothing new.
        assert await new_music.act(db, get_settings(), library_id) == {}

    # Only the server's owner chooses.
    friend = await signed_in(app, "friend", admin=owner)

    friend_sid = await connection(friend)
    assert (await friend.get(f"/api/libraries/{friend_sid}/new-music")).status_code == 403


async def test_what_cant_be_done_is_said(app: FastAPI, plex: FakePlex) -> None:
    """No fanart.tv key: no logos; tag editing off: lyrics looked up, not written."""
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        await db.execute(update(Library).values(local_path_prefix="/music"))
        await db.commit()
    body = {"logos": True, "covers": False, "lyrics": True, "lyrics_write": {"sidecar": True}}
    since = dt.datetime.fromisoformat(
        (await owner.put(f"/api/libraries/{sid}/new-music", json=body, headers=CSRF)).json()[
            "since"
        ]
    )
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Library.id))
        assert library_id is not None
        later = since + dt.timedelta(minutes=1)
        await db.execute(update(Album).where(Album.item_key == 202).values(first_seen_at=later))
        await db.execute(update(Artist).where(Artist.item_key == 101).values(first_seen_at=later))
        await db.commit()
        done = await new_music.act(db, get_settings(), library_id)
        assert done == {"artists": 1, "albums": 1, "lyrics": 1}
        lookup = await db.scalar(select(FileScan).where(FileScan.kind == "lyrics"))
        assert lookup is not None and "write" not in lookup.params
        note = await db.scalar(select(Notification).where(Notification.key.like("new-music:%")))
        assert note is not None and note.detail is not None
        assert "No logos: fanart.tv isn't set up" in note.detail
        assert "Lyrics only looked up, not written: tag editing is off." in note.detail


async def test_an_artist_seen_after_its_albums_is_new_once(app: FastAPI, plex: FakePlex) -> None:
    """An artist first seen a scan after its albums is new once, not at every scan after."""
    owner, sid = await owner_with_own_library(app)
    body = {"logos": False, "covers": True, "lyrics": False}
    since = dt.datetime.fromisoformat(
        (await owner.put(f"/api/libraries/{sid}/new-music", json=body, headers=CSRF)).json()[
            "since"
        ]
    )
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Library.id))
        assert library_id is not None
        album_at = since + dt.timedelta(minutes=1)
        await db.execute(update(Album).where(Album.item_key == 200).values(first_seen_at=album_at))
        await db.execute(
            update(Artist)
            .where(Artist.item_key == 100)
            .values(first_seen_at=album_at + dt.timedelta(minutes=3))
        )
        await db.commit()
        assert await new_music.act(db, get_settings(), library_id) == {
            "artists": 1,
            "albums": 1,
            "covers": 1,
        }
        assert await new_music.act(db, get_settings(), library_id) == {}
        assert await new_music.act(db, get_settings(), library_id) == {}
        notes = await db.scalars(select(Notification).where(Notification.key.like("new-music:%")))
        assert len(list(notes)) == 1


async def test_several_close_together_are_one_total(app: FastAPI, plex: FakePlex) -> None:
    """The bell gives one total for what came close together, each album and artist once."""
    owner, sid = await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)
    arrived = [
        new_music.Arrived(
            albums=[1, 2], artists=[10, 11], names=["Lifehouse · Who We Are", "Pool · One"],
            doing=["logos", "lyrics"], notes=["No logos."],
        ),
        new_music.Arrived(artists=[12], names=["The Fray"], doing=["logos"], waiting=True),
        new_music.Arrived(
            albums=[2, 3, 4, 5], artists=[10], names=["Pool · One", "Pool · Two", "Pool · Three"],
            doing=["covers"], notes=["No logos."],
        ),
    ]  # fmt: skip
    async with get_sessionmaker()() as db:
        me = await db.scalar(select(User.id).where(User.username == "owner"))
        for hours, one in enumerate(arrived):
            title, detail = new_music.told([one])
            await raise_problem(
                db,
                Problem(
                    key=f"new-music:{sid}:{hours}", user_id=me, level="info", title=title,
                    detail=detail, link=None, about=one.model_dump(),
                ),
                now - dt.timedelta(hours=hours),
            )  # fmt: skip
        await db.commit()
    [one] = (await owner.get("/api/notifications")).json()["items"]
    assert (one["title"], len(one["ids"]), one["parts"]) == (
        "New in your library: 5 albums and 3 new artists",
        3,
        [],
    )
    assert one["detail"] == (
        "Lifehouse · Who We Are, Pool · One, Pool · Two and 2 more. "
        "Getting logos, best covers, and lyrics. No logos."
    )
    assert new_music.told(arrived[1:2]) == (
        "New in your library: 1 new artist",
        "The Fray. Getting logos. They start once the artwork job running now is done.",
    )
