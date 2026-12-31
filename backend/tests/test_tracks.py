"""Play's Tracks page: every track as a table, searched, filtered, sorted and paged, with
what its columns show; only what each person's own Plex account can see."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import take_in
from humpback.artist_flags import FLAGS
from humpback.db import get_sessionmaker
from humpback.db.models import ArtistArea, LibraryConnection, MediaFile, TrackAnalysis, User
from humpback.tags.read import LYRICS_READER
from tests.fakes import FakePlex
from tests.own import connection, owner_with_own_library, signed_in

pytestmark = pytest.mark.db


async def test_every_track_as_a_table(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"

    # (Every version a row of its own here: listing each song once is tested below.)
    async def titles(**params: Any) -> list[str]:
        response = await owner.get(url, params={"versions": "all", **params})
        assert response.status_code == 200, response.text
        return [t["title"] for t in response.json()["items"]]

    # As it comes: by artist, then each album (by year) as its tracks are.
    page = (await owner.get(url, params={"versions": "all"})).json()
    assert page["total"] == 6 and page["formats"] == ["flac"]
    assert [t["title"] for t in page["items"]] == [
        "Glory Box",
        "Paranoid Android",
        "Karma Police",
        "Karma Police (Remastered)",
        "Lucky",
        "Secret Song",
    ]
    android = page["items"][1]
    assert android | {"last_played": None, "added_at": None} == {
        "item_key": 300,
        "title": "Paranoid Android",
        "artist": "Radiohead",
        "album_artist": "Radiohead",
        "artist_item_key": 100,
        "artist_parts": [{"text": "Radiohead", "item_key": 100}],
        "album_title": "OK Computer",
        "album_item_key": 200,
        "album_thumb": android["album_thumb"],
        "year": 1997,
        "disc": 1,
        "number": 2,
        "duration_ms": 240_000,
        "plays": 5,
        "recent_plays": 0,
        "last_played": None,
        "user_rating": 10.0,
        "added_at": None,
        "popularity": 1000,
        "popularity_score": 60.0,
        "listenbrainz_listeners": None,
        "genres": ["Rock"],
        "format": "flac",
        "size": android["size"],
        "lyrics": None,
        "versions": 1,
        "cover_of": None,
        "key": None,
        "tempo": None,
        "sounds_like": [],
        "country": "GB",  # (the library's country tag: "United Kingdom")
        "flag": None,
    }
    assert android["last_played"] is not None
    # (An album with no genres: its artist's.)
    assert page["items"][0]["genres"] == ["Trip Hop"]

    # Sorted by any column, either way.
    assert (await titles(sort="plays", desc=True))[0] == "Paranoid Android"
    assert (await titles(sort="title"))[:2] == ["Glory Box", "Karma Police"]
    assert (await titles(sort="year", desc=True))[:2] == [
        "Secret Song",
        "Karma Police (Remastered)",
    ]
    assert (await titles(sort="popularity", desc=True))[2] == "Paranoid Android"
    # Paged.
    second = (await owner.get(url, params={"versions": "all", "offset": 2, "limit": 2})).json()
    assert [t["title"] for t in second["items"]] == ["Karma Police", "Karma Police (Remastered)"]
    assert second["total"] == 6 and second["formats"] == []

    # Searched by title, artist or album.
    assert await titles(q="portis") == ["Glory Box"]
    assert await titles(q="oknotok") == ["Karma Police (Remastered)", "Lucky"]
    # Filtered: rating, played or not, years, file type.
    assert await titles(rating=5) == ["Paranoid Android"]
    assert len(await titles(rating=0)) == 5
    assert await titles(played="yes") == ["Paranoid Android"]
    assert len(await titles(played="no")) == 5
    assert await titles(year_from=2000) == ["Karma Police (Remastered)", "Lucky", "Secret Song"]
    assert await titles(year_from=1990, year_to=1999) == [
        "Glory Box",
        "Paranoid Android",
        "Karma Police",
    ]
    assert len(await titles(format="flac")) == 6
    assert await titles(format="mp3") == []
    assert await titles(added_days=1) == []  # (the fake library was added long ago)
    # By genre, style or mood: the track's, its album's or its artist's; every one asked for.
    tags = {
        t["name"]: t["id"]
        for kind in ("genre", "mood")
        for t in (
            await owner.get(f"/api/libraries/{sid}/library/tags", params={"kind": kind})
        ).json()
    }
    assert await titles(tag=tags["Trip Hop"]) == ["Glory Box"]
    assert len(await titles(tag=tags["Rock"])) == 5
    both = await titles(tag=[tags["Rock"], tags["Melancholy"]])
    assert both == ["Paranoid Android", "Karma Police", "Karma Police (Remastered)", "Lucky"]

    # Lyrics, from the files read for them.
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        conn = await db.scalar(
            select(LibraryConnection).where(LibraryConnection.user_id == user_id)
        )
        assert conn is not None
        for key, kind in ((304, "synced"), (300, None), (301, "word"), (303, "instrumental")):
            db.add(
                MediaFile(
                    library_id=conn.library_id,
                    path=f"{key}.flac",
                    size=1,
                    mtime=1.0,
                    tags={},
                    item_key=key,
                    reader=LYRICS_READER,
                    lyrics=kind,
                )
            )
        await db.commit()
    # With lyrics: any words (not an instrumental); synced: by the line or the word; by the word.
    assert await titles(lyrics="yes") == ["Glory Box", "Karma Police"]
    assert await titles(lyrics="synced") == ["Glory Box", "Karma Police"]
    assert await titles(lyrics="word") == ["Karma Police"]
    assert len(await titles(lyrics="no")) == 4
    rows = {
        t["title"]: t["lyrics"]
        for t in (await owner.get(url, params={"versions": "all"})).json()["items"]
    }
    assert (rows["Glory Box"], rows["Paranoid Android"], rows["Lucky"]) == (
        "synced",
        "none",
        "instrumental",
    )
    assert rows["Secret Song"] is None  # (no file read for it)

    # Not what isn't there to choose from.
    for bad in ({"sort": "colour"}, {"rating": 6}, {"format": "../x"}, {"limit": 500}):
        assert (await owner.get(url, params=bad)).status_code == 422

    # Someone else sees the same library.
    friend = await signed_in(app, "friend", admin=owner)
    friend_sid = await connection(friend)
    theirs = (
        await friend.get(f"/api/libraries/{friend_sid}/library/tracks", params={"versions": "all"})
    ).json()
    assert theirs["total"] == 6


async def test_each_song_once_with_its_versions(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"

    # Karma Police (OK Computer, 1997) and its 2017 remaster: one row, the oldest, with 2.
    page = (await owner.get(url)).json()
    assert page["total"] == 5
    rows = {t["title"]: t["versions"] for t in page["items"]}
    assert rows == {
        "Glory Box": 1,
        "Paranoid Android": 1,
        "Karma Police": 2,
        "Lucky": 1,
        "Secret Song": 1,
    }
    karma = next(t for t in page["items"] if t["title"] == "Karma Police")
    assert karma["year"] == 1997

    # Its versions, oldest first, with every column.
    versions = (await owner.get(url, params={"versions_of": karma["item_key"]})).json()
    assert [(t["title"], t["year"]) for t in versions["items"]] == [
        ("Karma Police", 1997),
        ("Karma Police (Remastered)", 2017),
    ]
    assert versions["total"] == 2
    assert all(t["versions"] == 1 and t["album_title"] for t in versions["items"])

    # Filtered first: only the remaster from 2000 on, so it's the one shown (on its own).
    later = (await owner.get(url, params={"year_from": 2000})).json()["items"]
    assert [(t["title"], t["versions"]) for t in later][:1] == [("Karma Police (Remastered)", 1)]
    # Paged by songs, not tracks.
    second = (await owner.get(url, params={"offset": 2, "limit": 2})).json()
    assert second["total"] == 5 and len(second["items"]) == 2
    assert (await owner.get(url, params={"versions_of": 99999})).json()["items"] == []


async def test_covers_marked(app: FastAPI, plex: FakePlex) -> None:
    """A cover says whose song it is (when cover songs are on and it's been looked up)."""
    import datetime as dt

    from humpback.db.models import SongCover

    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        db.add(
            SongCover(
                artist_key="portishead", title_norm="glory box", status="cover",
                original_artist="Radiohead", original_title="Karma Police",
                original_artist_key="radiohead", original_title_norm="karma police",
                source="secondhandsongs",
                original_url="https://secondhandsongs.com/performance/1",
                performance_url="https://secondhandsongs.com/performance/2",
                tried="secondhandsongs", requests=0, checked_at=dt.datetime.now(dt.UTC),
            )
        )  # fmt: skip
        await db.commit()
        await take_in.covers_everywhere(db)
    rows = (
        await owner.get(f"/api/libraries/{sid}/library/tracks", params={"sort": "title"})
    ).json()
    marked = {r["title"]: r["cover_of"] for r in rows["items"]}
    assert marked["Glory Box"] == {"artist": "Radiohead", "title": "Karma Police"}
    assert marked["Paranoid Android"] is None

    # Filtered: the covers, the rest, and the originals of the library's covers.
    async def titles(which: str) -> list[str]:
        url = f"/api/libraries/{sid}/library/tracks"
        got = await owner.get(url, params={"covers": which, "sort": "title"})
        return [r["title"] for r in got.json()["items"]]

    assert await titles("only") == ["Glory Box"]
    assert "Glory Box" not in await titles("none")
    assert "Paranoid Android" in await titles("none")
    assert [t for t in await titles("originals") if not t.startswith("Karma Police")] == []
    assert await titles("originals")


async def test_the_listed_version_by_its_albums_kind(app: FastAPI, plex: FakePlex) -> None:
    """The version listed: an album's before a live one's (even an older live one), and its
    versions list just what its count counted."""
    from sqlalchemy import update

    from humpback.db.models import Album, ItemTag, Library, Tag

    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Library.id))
        assert library_id is not None
        # The remaster's album: live, and older than OK Computer.
        await db.execute(update(Album).where(Album.item_key == 201).values(year=1990))
        live = Tag(library_id=library_id, kind="subformat", name="Live")
        db.add(live)
        await db.flush()
        db.add(ItemTag(library_id=library_id, item_key=201, tag_id=live.id))
        await db.commit()
    page = (await owner.get(url)).json()["items"]
    karma = next(t for t in page if t["title"].startswith("Karma Police"))
    assert (karma["title"], karma["album_title"], karma["versions"]) == (
        "Karma Police",
        "OK Computer",
        2,
    )
    versions = (await owner.get(url, params={"versions_of": karma["item_key"]})).json()
    assert len(versions["items"]) == karma["versions"]

    # A bootleg (named after its date) is live too, tagged or not.
    async with get_sessionmaker()() as db:
        await db.execute(ItemTag.__table__.delete().where(ItemTag.item_key == 201))
        await db.execute(
            update(Album).where(Album.item_key == 201).values(title="1990-06-19: Somewhere")
        )
        await db.commit()
    page = (await owner.get(url)).json()["items"]
    assert next(t for t in page if t["title"].startswith("Karma"))["album_title"] == "OK Computer"


async def test_a_rating_shows_at_once(app: FastAPI, plex: FakePlex) -> None:
    """Nothing is kept between requests: a rating filter's list is right as soon as a track
    has been rated."""
    from tests.fakes import CSRF

    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"

    async def rated_at_least_four(sort: str = "artist") -> set[int]:
        got = (await owner.get(url, params={"rating": 4, "sort": sort})).json()
        assert got["total"] == len(got["items"])
        return {t["item_key"] for t in got["items"]}

    before = await rated_at_least_four()
    assert 303 not in before
    assert await rated_at_least_four("title") == before  # (the same list, sorted again)
    rated = await owner.post(
        f"/api/libraries/{sid}/ratings", json={"item_key": 303, "rating": 10}, headers=CSRF
    )
    assert rated.status_code == 200, rated.text
    assert await rated_at_least_four() == before | {303}


async def test_sorted_by_plays_in_the_last_30_days(app: FastAPI, plex: FakePlex) -> None:
    """On repeat's page: the tracks by how often they were listened to lately (the history,
    matched by artist and title as the play counts are)."""
    import datetime as dt

    from humpback.db.models import Listen
    from humpback.sync.parse import normalise_artist, normalise_title

    owner, sid = await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        user = (await db.scalars(select(User))).one()
        other = User(
            plex_account_id=4242,
            plex_uuid="someone-else",
            username="someone-else",
            plex_token_enc="x",
        )
        db.add(other)
        await db.flush()

        def listen(artist: str, title: str, days: int, who: int = user.id) -> Listen:
            return Listen(
                user_id=who, listened_at=now - dt.timedelta(days=days), source="lastfm",
                artist_name=artist, track_name=title,
                artist_key=normalise_artist(artist), track_key=normalise_title(title),
            )  # fmt: skip

        db.add_all(
            [
                *(listen("Radiohead", "Paranoid Android", d) for d in (1, 2, 29)),
                listen("Portishead", "Glory Box", 3),
                listen("Radiohead", "Karma Police", 5),
                listen("Radiohead", "Lucky", 31),  # (too long ago)
                listen("Somebody Else", "Lucky", 1),  # (another artist's song of that name)
                listen("Radiohead", "Lucky", 1, who=other.id),  # (someone else's listen)
            ]
        )
        await db.commit()

    url = f"/api/libraries/{sid}/library/tracks"
    page = (await owner.get(url, params={"sort": "recent", "desc": True})).json()
    top = [(t["title"], t["recent_plays"]) for t in page["items"]][:3]
    # (Karma Police before Glory Box at one each: then by artist, as every sort goes on.)
    assert top[0] == ("Paranoid Android", 3)
    assert sorted(top[1:]) == [("Glory Box", 1), ("Karma Police", 1)]
    assert all(t["recent_plays"] == 0 for t in page["items"][3:])
    assert page["total"] == len(page["items"])
    # Every version of a song has its song's count, and other sorts say it too.
    every = (await owner.get(url, params={"versions": "all"})).json()["items"]
    assert {t["title"]: t["recent_plays"] for t in every if t["title"].startswith("Karma")} == {
        "Karma Police": 1,
        "Karma Police (Remastered)": 1,
    }
    assert next(t for t in every if t["title"] == "Lucky")["recent_plays"] == 0


async def test_sorted_by_the_albums_artist(app: FastAPI, plex: FakePlex) -> None:
    """By artist: by the album's artist, so a featured artist doesn't take a track away from
    the rest of its album (the albums by year, each in its own order); on a compilation of
    various artists, by the track's own artist. Further sorts break ties in turn; the count of
    every version is there for the page's note."""
    from sqlalchemy import update

    from humpback.db.models import Album, Artist, Library, Track

    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"
    async with get_sessionmaker()() as db:
        for key, by in ((300, "Radiohead feat. Zed"), (301, "Radiohead (featuring Abe)")):
            await db.execute(update(Track).where(Track.item_key == key).values(original_title=by))
        await db.commit()

    def radiohead(page: dict[str, Any]) -> list[int]:
        return [t["item_key"] for t in page["items"] if t["item_key"] in (300, 301, 302)]

    every = (await owner.get(url, params={"versions": "all"})).json()
    # OK Computer (1997): Paranoid Android (2), Karma Police (6); then OKNOTOK (2017). Not
    # by the names, which would put both after OKNOTOK's, and Zed after Abe.
    assert radiohead(every) == [300, 301, 302]
    assert every["every"] == every["total"]

    songs = (await owner.get(url)).json()
    # Each song once: Karma Police's remaster under it, counted in every version.
    assert radiohead(songs) == [300, 301]
    assert songs["every"] == songs["total"] + 1

    # The year, newest first; then by title, Z to A.
    by_year = (
        await owner.get(
            url, params={"versions": "all", "sort": "year", "desc": True, "then": ["title:desc"]}
        )
    ).json()
    assert radiohead(by_year) == [302, 300, 301]
    by_year = (
        await owner.get(url, params={"versions": "all", "sort": "year", "then": ["title"]})
    ).json()
    assert radiohead(by_year) == [301, 300, 302]

    # OKNOTOK as a compilation of various artists: Karma Police by its own artist, Radiohead,
    # with Radiohead's (after OK Computer, which is older); by its own artist as written, so
    # "Zed feat. Radiohead" goes under Z.
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(select(Library.id))
        db.add(
            Artist(
                library_id=library_id,
                item_key=199,
                section_key="3",
                title="Various Artists",
                last_seen_at=dt.datetime.now(dt.UTC),
            )
        )
        await db.execute(update(Album).where(Album.item_key == 201).values(artist_item_key=199))
        await db.execute(
            update(Track)
            .where(Track.item_key == 302)
            .values(artist_item_key=199, original_title="Radiohead")
        )
        await db.commit()
    every = (await owner.get(url, params={"versions": "all"})).json()
    assert radiohead(every) == [300, 301, 302]
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Track).where(Track.item_key == 302).values(original_title="Zed feat. Radiohead")
        )
        await db.commit()
    every = (await owner.get(url, params={"versions": "all"})).json()
    assert every["items"][-1]["item_key"] == 302  # (no artist here comes after Z)

    for wrong in (["nothing"], ["year:up"], ["year", "plays", "title"]):
        assert (await owner.get(url, params={"then": wrong})).status_code == 422


async def test_the_album_artist_as_a_column(app: FastAPI, plex: FakePlex) -> None:
    """Whose album each track is on, whoever the track's by: shown, sorted and filtered by."""
    from sqlalchemy import update

    from humpback.db.models import Track

    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Track).where(Track.item_key == 300).values(original_title="Aerial Ruin")
        )
        await db.commit()

    async def rows(**params: Any) -> list[tuple[str, str, str]]:
        response = await owner.get(url, params={"versions": "all", **params})
        assert response.status_code == 200, response.text
        return [(t["title"], t["artist"], t["album_artist"]) for t in response.json()["items"]]

    split = ("Paranoid Android", "Aerial Ruin", "Radiohead")
    every = await rows(sort="album_artist")
    assert split in every
    names = [album_artist for _, _, album_artist in every]
    assert names == sorted(names)
    assert [n for _, _, n in await rows(sort="album_artist", desc=True)] == names[::-1]

    theirs = await rows(cf="album_artist:only:Radiohead")
    assert split in theirs and {n for _, _, n in theirs} == {"Radiohead"}
    rest = await rows(cf="album_artist:not:Radiohead")
    assert len(rest) == len(every) - len(theirs) and split not in rest
    assert await rows(cf="album_artist:only:Aerial Ruin") == []

    values = (await owner.get(f"{url}/values", params={"column": "album_artist"})).json()
    assert [v["value"] for v in values["values"]] == sorted(set(names))
    index = await owner.get(f"{url}/index", params={"sort": "album_artist"})
    assert index.status_code == 200 and index.json()


async def test_where_each_tracks_artist_is_from(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        # Portishead: MusicBrainz says Sweden (for the test). Radiohead has the library's "United
        # Kingdom"; Secret Band isn't known anywhere.
        name_key = await db.scalar(text("SELECT name_key FROM artists WHERE item_key = 101"))
        await db.execute(text("DELETE FROM artist_areas WHERE key = :k"), {"k": f"name:{name_key}"})
        db.add(
            ArtistArea(
                key=f"name:{name_key}", country_code="SE", checked_at=dt.datetime.now(dt.UTC)
            )
        )
        await db.commit()
    try:
        page = await owner.get(f"/api/libraries/{sid}/library/tracks", params={"versions": "all"})
        assert {t["title"]: t["country"] for t in page.json()["items"]} == {
            "Glory Box": "SE",
            "Paranoid Android": "GB",
            "Karma Police": "GB",
            "Karma Police (Remastered)": "GB",
            "Lucky": "GB",
            "Secret Song": None,
        }
    finally:
        async with get_sessionmaker()() as db:  # areas are kept across tests: leave it clean
            await db.execute(
                text("DELETE FROM artist_areas WHERE key = :k"), {"k": f"name:{name_key}"}
            )
            await db.commit()


async def test_an_artists_own_flag(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE artists SET mbid = :m WHERE item_key = 101"), {"m": next(iter(FLAGS))}
        )
        await db.commit()
    page = await owner.get(f"/api/libraries/{sid}/library/tracks", params={"versions": "all"})
    flags = {t["title"]: t["flag"] for t in page.json()["items"]}
    assert flags.pop("Glory Box") == "hif"
    assert flags and set(flags.values()) == {None}
    # On the artist's page too; nobody else's.
    artists = f"/api/libraries/{sid}/library/artists"
    assert (await owner.get(f"{artists}/101")).json()["flag"] == "hif"
    others = {t["artist_item_key"] for t in page.json()["items"]} - {101}
    for key in others:
        assert (await owner.get(f"{artists}/{key}")).json()["flag"] is None


async def test_what_tracks_sound_like_as_columns_and_filters(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"
    folk, pop_folk = "Folk, World, & Country---Folk", "Pop---Folk"
    analysed: dict[int, tuple[dict[str, Any], list[Any]]] = {
        # (key, its strength, tempo, its strength; styles likeliest first)
        300: (
            _measures("C", "major", 0.8, 75.4, 0.5),
            [[folk, 0.3], ["Rock---Pop Rock", 0.2], ["Rock---Folk Rock", 0.1]],
        ),
        301: (_measures("A", "minor", 0.9, 120, 0.5), [["Rock---Pop Rock", 0.4]]),
        303: (_measures("C", "major", 0.3, 90, 0.1), [["Rock---Indie Rock", 0.1]]),  # (unsure)
        304: (
            _measures("C", "major", 0.6, 100, 0.3),
            [["Electronic---Trip Hop", 0.5], [pop_folk, 0.2]],
        ),
    }  # fmt: skip
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        conn = await db.scalar(
            select(LibraryConnection).where(LibraryConnection.user_id == user_id)
        )
        assert conn is not None
        for key, (measures, styles) in analysed.items():
            db.add(
                TrackAnalysis(
                    library_id=conn.library_id,
                    item_key=key,
                    audio_id=str(key),
                    measures=measures,
                    styles=styles,
                )
            )
        await db.commit()

    async def titles(*cf: str, **params: Any) -> list[str]:
        response = await owner.get(url, params={"versions": "all", "cf": list(cf), **params})
        assert response.status_code == 200, response.text
        return [t["title"] for t in response.json()["items"]]

    # Each row's key, tempo and styles, when the analysis is sure of them.
    rows = {
        t["title"]: t for t in (await owner.get(url, params={"versions": "all"})).json()["items"]
    }
    android = rows["Paranoid Android"]
    assert (android["key"], android["tempo"], android["sounds_like"]) == (
        "C major",
        75,
        ["Folk", "Pop Rock"],
    )
    lucky = rows["Lucky"]
    assert (lucky["key"], lucky["tempo"], lucky["sounds_like"]) == (None, None, [])
    assert rows["Secret Song"]["sounds_like"] == []

    # Sorted by them.
    assert (await titles(sort="tempo", desc=True))[:3] == [
        "Karma Police",
        "Glory Box",
        "Paranoid Android",
    ]
    assert (await titles(sort="key"))[:3] == ["Karma Police", "Glory Box", "Paranoid Android"]
    assert (await titles(sort="sounds"))[:2] == ["Paranoid Android", "Karma Police"]

    # Filtered by a column's values: only those, or all but those; empty: none known.
    assert await titles("key:only:C major") == ["Glory Box", "Paranoid Android"]
    assert await titles("key:only:C major", "key:only:A minor") == [
        "Glory Box",
        "Paranoid Android",
        "Karma Police",
    ]
    assert await titles("key:only:") == ["Karma Police (Remastered)", "Lucky", "Secret Song"]
    assert await titles("key:not:", "key:not:A minor") == ["Glory Box", "Paranoid Android"]
    assert await titles(f"sounds:not:{folk}") == [
        "Glory Box",
        "Karma Police",
        "Karma Police (Remastered)",
        "Lucky",
        "Secret Song",
    ]
    assert await titles("sounds:only:Rock---Pop Rock") == ["Paranoid Android", "Karma Police"]
    assert await titles("sounds:only:Rock---Folk Rock") == []  # (not sure enough of it)
    # The tempo by a range.
    assert await titles("tempo:from:80") == ["Glory Box", "Karma Police"]
    assert await titles("tempo:from:70", "tempo:to:100") == ["Glory Box", "Paranoid Android"]
    # The other columns too, as the rows show them; with the page's own filters.
    tags = {
        t["name"]: t["id"]
        for t in (
            await owner.get(f"/api/libraries/{sid}/library/tags", params={"kind": "genre"})
        ).json()
    }
    assert await titles(f"genre:only:{tags['Trip Hop']}") == ["Glory Box"]
    without_rock = sorted(t for t, r in rows.items() if "Rock" not in r["genres"])
    assert sorted(await titles(f"genre:not:{tags['Rock']}")) == without_rock
    nineties = sorted(t for t, r in rows.items() if r["year"] == 1997)
    assert sorted(await titles("year:only:1997")) == nineties
    assert await titles("artist:only:Portishead") == ["Glory Box"]
    assert await titles("format:not:flac") == []
    assert await titles("key:only:C major", rating=5) == ["Paranoid Android"]
    for bad in ("colour:only:x", "tempo:from:fast", "key:maybe:C major"):
        assert (await owner.get(url, params={"cf": bad})).status_code == 422

    # A column's values, for its filter: those every other filter lets through.
    async def values(column: str, *cf: str, **params: Any) -> list[tuple[str, str]]:
        response = await owner.get(
            f"{url}/values", params={"column": column, "cf": list(cf), **params}
        )
        assert response.status_code == 200, response.text
        return [(v["value"], v["label"]) for v in response.json()["values"]]

    assert await values("key") == [
        ("", "Not known"),
        ("C major", "C major"),
        ("A minor", "A minor"),
    ]
    # (Its own filter left out: the others still there to choose.)
    assert await values("key", "key:only:C major") == await values("key")
    assert await values("key", "sounds:only:Rock---Pop Rock") == [
        ("C major", "C major"),
        ("A minor", "A minor"),
    ]
    assert await values("sounds") == [
        ("", "Not known"),
        (folk, "Folk (Folk, World, & Country)"),
        (pop_folk, "Folk (Pop)"),
        ("Rock---Pop Rock", "Pop Rock"),
        ("Electronic---Trip Hop", "Trip Hop"),
    ]
    assert await values("sounds", find="pop") == [("Rock---Pop Rock", "Pop Rock")]
    assert ("flac", "FLAC") in await values("format")
    assert (str(tags["Trip Hop"]), "Trip Hop") in await values("genre")
    assert ("Portishead", "Portishead") in await values("artist")
    assert (await owner.get(f"{url}/values", params={"column": "title"})).status_code == 422


def _measures(
    key: str, mode: str, key_strength: float, bpm: float, tempo_strength: float
) -> dict[str, Any]:
    return {
        "key": key,
        "mode": mode,
        "key_strength": key_strength,
        "tempo_bpm": bpm,
        "tempo_strength": tempo_strength,
    }


async def test_a_list_plays_as_it_is_filtered_and_sorted(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback.api.routes import tracks
    from tests.test_own_playing import HEAD, _titles

    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/player/queues"

    async def played(**body: Any) -> list[str]:
        response = await owner.post(url, json={"kind": "tracks", **body}, headers=HEAD)
        assert response.status_code == 200, response.text
        return _titles(response.json())

    # Everything the list lets through, in its order (whatever was on screen), from where asked.
    everything = {"versions": "all", "sort": "title"}
    assert await played(tracks=everything) == [
        "Glory Box",
        "Karma Police",
        "Karma Police (Remastered)",
        "Lucky",
        "Paranoid Android",
        "Secret Song",
    ]
    radiohead = {"versions": "all", "q": "radiohead", "sort": "title", "desc": True}
    assert await played(tracks=radiohead) == [
        "Paranoid Android",
        "Lucky",
        "Karma Police (Remastered)",
        "Karma Police",
    ]
    queue = await owner.post(
        url, json={"kind": "tracks", "tracks": radiohead, "start_item_key": 300}, headers=HEAD
    )
    assert queue.json()["selected_item_id"] == 1

    # Shuffled: every one of them, the one asked for first (Paranoid Android).
    shuffled = await owner.post(
        url,
        json={"kind": "tracks", "tracks": everything, "shuffle": True, "start_item_key": 300},
        headers=HEAD,
    )
    assert shuffled.json()["shuffled"] is True
    assert sorted(_titles(shuffled.json())) == sorted(await played(tracks=everything))

    # At most so many: in order, from a little before the one asked for; shuffled, any of them.
    monkeypatch.setattr(tracks, "QUEUE_MOST", 3)
    monkeypatch.setattr(tracks, "QUEUE_BEFORE", 1)
    listed = await owner.get(f"/api/libraries/{sid}/library/tracks", params=everything)
    key = {t["title"]: t["item_key"] for t in listed.json()["items"]}
    assert await played(tracks=everything, start_item_key=key["Karma Police"]) == [
        "Glory Box",
        "Karma Police",
        "Karma Police (Remastered)",
    ]
    assert await played(tracks=everything, start_item_key=key["Paranoid Android"]) == [
        "Lucky",
        "Paranoid Android",
        "Secret Song",
    ]
    for _ in range(5):
        some = await owner.post(
            url,
            json={"kind": "tracks", "tracks": everything, "shuffle": True, "start_item_key": 300},
            headers=HEAD,
        )
        titles = _titles(some.json())
        assert len(titles) == 3 and titles[0] == "Paranoid Android"

    # Nothing let through, or a filter it can't use.
    nothing = await owner.post(
        url, json={"kind": "tracks", "tracks": {"q": "nobody at all"}}, headers=HEAD
    )
    assert nothing.status_code == 422
    bad = await owner.post(
        url, json={"kind": "tracks", "tracks": {"cf": ["colour:only:red"]}}, headers=HEAD
    )
    assert bad.status_code == 422
    missing = await owner.post(url, json={"kind": "tracks"}, headers=HEAD)
    assert missing.status_code == 422


async def test_filtered_by_stars_and_not_played_lately(app: FastAPI, plex: FakePlex) -> None:
    """Any of the ratings asked for (each with the half star below it), and the tracks not
    played in a while (never played among them); also to play."""
    from tests.fakes import CSRF

    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/library/tracks"

    async def keys(**params: Any) -> list[int]:
        response = await owner.get(url, params={"versions": "all", **params})
        assert response.status_code == 200, response.text
        return sorted(t["item_key"] for t in response.json()["items"])

    every = await keys()
    assert len(every) == 6
    for key, rating in ((301, 7), (303, 4)):  # (3½ stars; 2 stars)
        rated = await owner.post(
            f"/api/libraries/{sid}/ratings", json={"item_key": key, "rating": rating}, headers=CSRF
        )
        assert rated.status_code == 200, rated.text
    # (Paranoid Android, 300, has five stars.)
    assert await keys(stars=5) == [300]
    assert await keys(stars=4) == [301]  # (3½ counts with four)
    assert await keys(stars=[2, 5]) == [300, 303]
    assert await keys(stars=0) == [k for k in every if k not in (300, 301, 303)]
    assert await keys(stars=[0, 2, 4, 5]) == every
    assert await keys(stars=1) == []
    assert (await owner.get(url, params={"stars": 6})).status_code == 422

    # Paranoid Android was played just now; the rest never.
    assert await keys(not_played_days=365) == [k for k in every if k != 300]
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "UPDATE user_item_state SET last_viewed_at = now() - interval '400 days', "
                "last_listened_at = NULL WHERE item_key = 300"
            )
        )
        await db.commit()
    assert await keys(not_played_days=365) == every
    assert await keys(not_played_days=500) == [k for k in every if k != 300]

    # Played as it's filtered.
    from tests.test_own_playing import HEAD, _titles

    played = await owner.post(
        f"/api/libraries/{sid}/player/queues",
        json={"kind": "tracks", "tracks": {"stars": [4, 5], "versions": "all", "sort": "title"}},
        headers=HEAD,
    )
    assert played.status_code == 200, played.text
    assert _titles(played.json()) == ["Karma Police", "Paranoid Android"]


async def test_grouped_by_artist_or_year(app: FastAPI, plex: FakePlex) -> None:
    """The list's artists (the albums') or years, A to Z or oldest first, with how many of the
    tracks each has, under the same filters; an artist's tracks by its key."""
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/library/tracks"

    async def groups(**params: Any) -> list[tuple[Any, str, int]]:
        response = await owner.get(f"{base}/groups", params={"versions": "all", **params})
        assert response.status_code == 200, response.text
        got = response.json()
        assert got["total"] == sum(g["count"] for g in got["groups"])
        return [(g["key"], g["name"], g["count"]) for g in got["groups"]]

    artists = await groups(by="artist")
    assert [name for _, name, _ in artists] == ["Portishead", "Radiohead", "Secret Band"]
    assert sum(n for _, _, n in artists) == 6
    radiohead = next(key for key, name, _ in artists if name == "Radiohead")
    listed = (await owner.get(base, params={"versions": "all", "artist_key": radiohead})).json()
    assert listed["total"] == dict((k, n) for k, _, n in artists)[radiohead]
    assert {t["artist"] for t in listed["items"]} == {"Radiohead"}

    years = await groups(by="year")
    assert [key for key, _, _ in years] == sorted(key for key, _, _ in years)
    assert (1997, "1997", 2) in years
    # Under the same filters.
    assert await groups(by="year", year_from=2000) == [
        (key, name, n) for key, name, n in years if key >= 2000
    ]
    assert await groups(by="artist", q="portis") == [
        (key, name, n) for key, name, n in artists if name == "Portishead"
    ]
    assert (await owner.get(f"{base}/groups", params={"by": "album"})).status_code == 422
