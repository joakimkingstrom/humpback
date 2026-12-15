"""Moving from Plekstender: one person's export taken in (humpback.plekstender_import)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import own_import, plekstender_import
from humpback.db import get_sessionmaker
from humpback.db.models import Gig, Listen, LiveShow, User
from tests.fakes import FakePlex
from tests.own import owner_with_own_library

THERE = 7  # the library's number in Plekstender
OFF = 9000  # its keys are other numbers than ours


def _listen(at: str, track: str, source: str = "plex") -> dict[str, Any]:
    return {
        "listened_at": at,
        "source": source,
        "artist_name": "Radiohead",
        "album_name": "OK Computer",
        "track_name": track,
        "artist_key": "radiohead",
        "album_key": "ok computer",
        "track_key": track.lower(),
        "duration_ms": 240000,
        "client": "Plexamp",
    }


async def _export(sid: int) -> dict[str, Any]:
    """What Plekstender's export would hold for a library with the same music, in another
    place and under other keys."""
    async with get_sessionmaker()() as db:
        ours = await own_import._tracks(db, sid)
    tracks = [
        [
            THERE,
            key + OFF,
            f"/plex/media{path}" if path else None,
            artist,
            title,
            album,
            (album_key or 0) + OFF,
            (artist_key or 0) + OFF,
        ]
        for key, path, artist, title, album, album_key, artist_key in ours
    ]
    return {
        "format": "plekstender-export",
        "version": 1,
        "user": "joakim01",
        "found": 1,
        "tracks": tracks,
        "states": [
            # Paranoid Android: rated here already (10), played more there.
            [
                THERE,
                300 + OFF,
                "track",
                2.0,
                "2026-01-01T10:00:00+00:00",
                9,
                1,
                "2026-11-01T10:00:00+00:00",
            ],
            [
                THERE,
                301 + OFF,
                "track",
                6.0,
                "2026-02-01T10:00:00+00:00",
                3,
                0,
                "2026-10-01T10:00:00+00:00",
            ],
            [THERE, 200 + OFF, "album", 9.0, "2026-03-01T10:00:00+00:00", 0, 0, None],
            [THERE, 101 + OFF, "artist", 7.0, "2026-04-01T10:00:00+00:00", 0, 0, None],
            [THERE, 4242, "track", 4.0, None, 1, 0, None],  # (a track that isn't here)
        ],
        "listens": [
            _listen("2026-10-01T10:00:00+00:00", "Karma Police"),
            _listen("2026-10-02T10:00:00+00:00", "Lucky", "lastfm"),
        ],
        "gigs": [
            {
                "date": "2017-06-23",
                "name": "Glastonbury",
                "venue": "Worthy Farm",
                "city": "Pilton",
                "country": "GB",
                "artists": [{"name": "Radiohead", "server_id": THERE, "rating_key": 100 + OFF}],
                "setlists": [{"artist": "Radiohead", "songs": [{"name": "Lucky"}]}],
                "source": "manual",
                "source_ref": None,
                "created_at": "2026-05-01T10:00:00+00:00",
            }
        ],
        "live_shows": [
            {
                "source": "jambase",
                "source_id": "jb-1",
                "name": "Portishead",
                "festival": False,
                "start_date": "2027-08-01",
                "start_time": "20:00",
                "status": "scheduled",
                "venue": "Roundhouse",
                "city": "London",
                "country": "GB",
                "performers": [{"name": "Portishead", "headliner": True}],
                "artists": [
                    {
                        "name": "Portishead",
                        "headliner": True,
                        "server_id": THERE,
                        "rating_key": 101 + OFF,
                    }
                ],
                "fetched_at": "2026-12-01T10:00:00+00:00",
                "starred_at": "2026-12-02T10:00:00+00:00",
                "ticket_at": "2026-12-03T10:00:00+00:00",
            }
        ],
    }


async def test_what_someone_had_in_plekstender_comes_over(app: FastAPI, plex: FakePlex) -> None:
    _, sid = await owner_with_own_library(app)
    data = await _export(sid)
    async with get_sessionmaker()() as db:
        user = await db.scalar(select(User).where(User.username == "owner"))
        assert user is not None
        came = await plekstender_import.take_in(db, user, data)
    assert came == {"items": 4, "listens": 2, "gigs": 1, "upcoming": 1, "no_library": 0}

    async with get_sessionmaker()() as db:
        states = {
            key: (rating, plays)
            for key, rating, plays in await db.execute(
                text(
                    "SELECT item_key, user_rating, view_count FROM user_item_state"
                    " WHERE library_id = :s AND item_key IN (100, 101, 200, 300, 301)"
                ),
                {"s": sid},
            )
        }
        # A rating given here stays; plays are the higher; the rest is as it was there.
        assert states == {100: (8, 0), 101: (7, 0), 200: (9, 0), 300: (10, 9), 301: (6, 3)}
        listens = (await db.scalars(select(Listen).order_by(Listen.listened_at))).all()
        assert [(x.track_name, x.source, x.client) for x in listens] == [
            ("Karma Police", "plex", "Plexamp"),
            ("Lucky", "lastfm", "Plexamp"),
        ]
        (gig,) = (await db.scalars(select(Gig))).all()
        assert (gig.name, str(gig.date), gig.setlists[0]["songs"]) == (
            "Glastonbury",
            "2017-06-23",
            [{"name": "Lucky"}],
        )
        # The artists are the library's here, not the keys they had there.
        assert gig.artists == [{"name": "Radiohead", "library_id": sid, "item_key": 100}]
        (show,) = (await db.scalars(select(LiveShow))).all()
        assert show.starred_at is not None and show.ticket_at is not None
        assert show.artists == [
            {"name": "Portishead", "headliner": True, "library_id": sid, "item_key": 101}
        ]

        # Again: nothing is doubled.
        again = await plekstender_import.take_in(db, user, data)
        assert (again["listens"], again["gigs"], again["upcoming"]) == (0, 0, 0)
        assert len((await db.scalars(select(Listen))).all()) == 2


async def test_a_file_that_isnt_an_export_is_refused(app: FastAPI, plex: FakePlex) -> None:
    await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        user = await db.scalar(select(User))
        assert user is not None
        with pytest.raises(plekstender_import.NotAnExport):
            await plekstender_import.take_in(db, user, {"format": "something else"})
        with pytest.raises(plekstender_import.NotAnExport):
            await plekstender_import.take_in(
                db, user, {"format": "plekstender-export", "version": 1, "user": "x", "found": 0}
            )


def test_where_the_music_folder_was_is_worked_out() -> None:
    ours = [(1, "/music/Radiohead/OK Computer/02 Paranoid Android.flac")]
    theirs = [(9, "/data/media/music/Radiohead/OK Computer/02 Paranoid Android.flac")]
    # (As little as tells them apart: /data/media/music/… there is /music/… here.)
    assert own_import.prefixes(theirs, ours) == ("/data/media", "/")
    assert own_import.prefixes([(9, "/elsewhere/x.flac")], ours) == (None, None)


def test_an_export_that_cant_be_read_says_why() -> None:
    import gzip

    whole = b'{"format": "plekstender-export", "version": 1}'
    assert plekstender_import.read_export(whole)["format"] == "plekstender-export"
    assert plekstender_import.read_export(gzip.compress(whole))["version"] == 1
    for raw, said in [
        (b"", "The export is empty"),
        (b"\n", "The export is empty"),
        (b'ERROR:  relation "users" does not exist', "it isn't JSON ('ERROR:"),
        (b"[1, 2]", "This isn't a Plekstender export"),
    ]:
        with pytest.raises(plekstender_import.NotAnExport, match=said.replace("(", r"\(")):
            plekstender_import.read_export(raw)


def test_the_plex_import_finds_where_the_music_folder_was_by_itself() -> None:
    from types import SimpleNamespace

    # (Track, path, artist, album, title, album, artist: the names differ, so only the file
    # can pair them.)
    ours = [(1, "/music/Radiohead/OK Computer/01 Airbag.flac", "radiohead", "ok", "Airbag", 2, 3)]
    theirs = [(10, "/data/media/music/Radiohead/OK Computer/01 Airbag.flac", "", "", "", 20, 30)]
    unmapped = SimpleNamespace(library_path_prefix=None, local_path_prefix=None)
    assert own_import.pair(unmapped, theirs, ours) == {10: 1}  # type: ignore[arg-type]
    # (A mapping set by hand still goes first.)
    wrong = SimpleNamespace(library_path_prefix="/elsewhere", local_path_prefix="/music")
    assert own_import.pair(wrong, theirs, ours) == {}  # type: ignore[arg-type]
