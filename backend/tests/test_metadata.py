"""Metadata taken in: what MusicBrainz says about the library's releases and what a paired
server passes on, used by the owner's rules (never, fill blanks, suggest, replace); the
packs a server signs; the spot checks that catch one that alters them; and taking out
everything one gave."""

from __future__ import annotations

import base64
import datetime as dt
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select

from humpback import claims, musicbrainz, take_in
from humpback.db import get_sessionmaker
from humpback.db.models import (
    Album,
    ArtistArea,
    BandMembers,
    Claim,
    ClaimPack,
    ItemTag,
    MediaFile,
    MetadataSuggestion,
    Peer,
    PeerMetadata,
    SongCover,
    Tag,
    Track,
)
from humpback.federation import metadata, signing
from tests.fakes import CSRF, FakePlex
from tests.test_federation import URL as PAIRINGS
from tests.test_federation import Away
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_shared_libraries import _pair

pytestmark = pytest.mark.db
API = "/api/metadata"
MB = "https://musicbrainz.org/ws/2"
RELEASE = "22222222-2222-4222-8222-222222222222"
RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
THOM = "8ed2e0b3-aa4c-4e13-bec3-dc7393ed4d6b"


def _release(**changes: Any) -> dict[str, Any]:
    """OK Computer, as MusicBrainz gives it (the two tracks the folder has)."""
    return {
        "id": RELEASE,
        "title": "OK Computer",
        "artist-credit": [{"name": "Radiohead", "artist": {"id": RADIOHEAD}}],
        "label-info": [{"label": {"name": "Parlophone"}}],
        "release-group": {
            "primary-type": "Album",
            "secondary-types": ["Live"],
            "first-release-date": "1997-05-21",
            "genres": [
                {"name": "alternative rock", "count": 9},
                {"name": "art rock", "count": 12},
            ],
        },
        "media": [
            {
                "position": 1,
                "tracks": [
                    {"position": 2, "title": "Paranoid Android"},
                    {"position": 6, "title": "Karma Police"},
                ],
            }
        ],
    } | changes


def _band() -> dict[str, Any]:
    return {
        "id": RADIOHEAD,
        "type": "Group",
        "country": "GB",
        "relations": [
            {
                "type": "member of band",
                "direction": "backward",
                "artist": {"id": THOM, "name": "Thom Yorke"},
                "attributes": ["lead vocals"],
                "begin": "1985",
                "ended": False,
            }
        ],
    }


class Source:
    """MusicBrainz, and how often it was asked."""

    def __init__(self, plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(musicbrainz, "INTERVAL", 0.0)
        monkeypatch.setattr(claims, "PAUSE", 0.0)
        monkeypatch.setattr(metadata, "PAUSE", 0.0)
        musicbrainz.clear_cache()
        self.release = _release()
        self.band = _band()
        self.asked: list[str] = []
        plex.router.get(url__startswith=f"{MB}/release/").mock(side_effect=self._release)
        plex.router.get(url__startswith=f"{MB}/artist/").mock(side_effect=self._artist)
        self.others: dict[str, dict[str, Any]] = {}  # recordings and songs, by path
        for kind in ("recording", "work"):
            plex.router.get(url__startswith=f"{MB}/{kind}/").mock(side_effect=self._other)

    def _other(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path)
        found = self.others.get(request.url.path.removeprefix("/ws/2"))
        return httpx.Response(200 if found else 404, json=found or {"error": "Not Found"})

    def _release(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path)
        assert request.url.params["inc"] == musicbrainz.RELEASE_DETAILS
        if not request.url.path.endswith(RELEASE):
            return httpx.Response(404, json={"error": "Not Found"})
        return httpx.Response(200, json=self.release)

    def _artist(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path)
        return httpx.Response(200, json=self.band)


async def _looked_up() -> None:
    from humpback.worker import look_up_release_claims, retake_metadata

    await look_up_release_claims.func()
    await retake_metadata.func()


async def _retaken() -> None:
    from humpback.worker import retake_metadata

    await retake_metadata.func()


async def _album(sid: int, title: str = "OK Computer") -> dict[str, Any]:
    async with get_sessionmaker()() as db:
        album = await db.scalar(select(Album).where(Album.library_id == sid, Album.title == title))
        assert album is not None
        genres = await db.scalars(
            select(Tag.name)
            .join(ItemTag, ItemTag.tag_id == Tag.id)
            .where(ItemTag.library_id == sid, ItemTag.rating_key == album.rating_key)
            .order_by(Tag.name)
        )
        return {
            "key": album.rating_key,
            "year": album.year,
            "released": album.released,
            "label": album.studio,
            "kind": album.release_type,
            "genres": list(genres),
        }


async def _rules(owner: httpx.AsyncClient, **body: Any) -> dict[str, Any]:
    put = await owner.put(f"{API}/rules", json=body, headers=CSRF)
    assert put.status_code == 200, put.text
    await _retaken()
    return dict(put.json())


# --- the rules ------------------------------------------------------------------------------


def test_the_starting_points() -> None:
    add, leave, keep = (claims.STARTS[name] for name in ("add", "leave", "keep"))
    # Add to my tags, don't change them: blanks filled; a friend's answers only offered.
    assert set(add["own"].values()) == {"fill", "never"} and add["own"]["identity"] == "never"
    assert add["friends"] | {"identity": "x"} == dict.fromkeys(claims.FIELDS, "suggest") | {
        "identity": "x"
    }
    assert add["friends"]["identity"] == "never"
    # Leave my tags alone: suggestions only. Keep everything up to date: replace, and a
    # friend one step behind.
    assert {leave["own"][name] for name in claims.ALBUM_FIELDS} == {"suggest"}
    assert {keep["own"][name] for name in claims.ALBUM_FIELDS} == {"replace"}
    assert {keep["friends"][name] for name in claims.ALBUM_FIELDS} == {"fill"}
    # Identity is never more than suggested, whatever is asked for.
    for start in claims.STARTS.values():
        assert start["own"]["identity"] in ("never", "suggest")
        assert start["friends"]["identity"] in ("never", "suggest")
    assert claims._fits("own", "identity", "replace") == "suggest"
    assert claims._fits("friends", "identity", "fill") == "never"
    assert claims.Rules().start == "add"


def test_what_kind_of_change_a_suggestion_is() -> None:
    kind = take_in.kind_of_change
    assert kind("genres", {"genres": []}, {"genres": ["Rock"]}) == "adds"
    assert kind("genres", {"genres": ["rock"]}, {"genres": ["Art Rock", "Rock"]}) == "more"
    assert kind("genres", {"genres": ["Rock", "Pop"]}, {"genres": ["Rock"]}) == "changes"
    assert kind("dates", {"date": None}, {"date": "1997"}) == "adds"
    assert kind("dates", {"date": "1997"}, {"date": "1997-05-21"}) == "more"
    assert kind("dates", {"date": "1998"}, {"date": "1997-05-21"}) == "changes"
    assert kind("dates", {"date": "1997-06-01"}, {"date": "1997-05-21"}) == "changes"
    assert kind("labels", {"label": None}, {"label": "Parlophone"}) == "adds"
    assert kind("labels", {"label": "EMI"}, {"label": "Parlophone"}) == "changes"
    assert kind("release_types", {"type": "Album"}, {"type": "Live"}) == "adds"
    assert kind("countries", {"code": None}, {"code": "GB"}) == "adds"
    assert kind("identity", {"title": "A"}, {"title": "B"}) == "changes"


def test_a_summary_never_says_no_to_what_it_holds() -> None:
    keys = [f"release/{i:08d}-0000-4000-8000-000000000000" for i in range(2000)]
    summary = metadata.summarise(keys)
    assert all(metadata.may_hold(summary, metadata.HASHES, key) for key in keys)
    others = [f"country/{i:08d}-0000-4000-8000-000000000000" for i in range(2000)]
    wrong = sum(metadata.may_hold(summary, metadata.HASHES, key) for key in others)
    assert wrong < 60  # about one in a hundred
    assert len(summary) < 3000


# --- this server's own lookups --------------------------------------------------------------


async def test_what_musicbrainz_says_fills_the_blanks(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    source = Source(plex, monkeypatch)
    before = await _album(sid)
    assert before["kind"] == "Album" and before["label"] is None
    await _looked_up()
    assert source.asked == [f"/ws/2/release/{RELEASE}"]

    # What the tags don't say is filled in; what they say stays.
    album = await _album(sid)
    assert (album["kind"], album["label"]) == ("Live", "Parlophone")
    assert album["year"] == before["year"] and album["genres"] == before["genres"]
    async with get_sessionmaker()() as db:
        (claim,) = await db.scalars(select(Claim))
        assert claim.key == f"release/{RELEASE}" and claim.peer_id is None
        assert claim.asked == f"{MB}/release/{RELEASE}?inc={musicbrainz.RELEASE_DETAILS}"
        assert claim.raw_hash and claim.value["genres"] == ["art rock", "alternative rock"]
        # (Nothing is written into the music files.)
        tags = list(await db.scalars(select(MediaFile.tags).where(MediaFile.library_id == sid)))
        assert not any("label" in (t or {}) for t in tags)
    # It's asked once: the answer is kept.
    await _looked_up()
    assert len(source.asked) == 1
    said = (await owner.get(API)).json()
    assert said["start"] == "add" and said["held"] == 1 and said["waiting"] == 0
    assert said["applied"]["release_types"] == 1 and said["applied"]["labels"] == 1

    # Replace keeps a field in step with the source...
    await _rules(owner, own={"dates": "replace", "genres": "replace"})
    album = await _album(sid)
    assert (album["year"], album["released"]) == (1997, dt.date(1997, 5, 21))
    assert album["genres"] == ["Alternative Rock", "Art Rock"]
    # ...and a field set to "never" is never changed: it's as the tags have it again.
    said = await _rules(owner, own={"release_types": "never", "labels": "never", "genres": "never"})
    assert said["start"] == "custom"
    album = await _album(sid)
    assert (album["kind"], album["label"], album["genres"]) == ("Album", None, before["genres"])
    assert album["released"] == dt.date(1997, 5, 21)  # (dates are still replaced)
    # A rule a field can't have is refused.
    bad = await owner.put(f"{API}/rules", json={"own": {"identity": "replace"}}, headers=CSRF)
    assert bad.status_code == 422


async def test_suggestions_are_offered_and_an_accepted_one_stays(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    source = Source(plex, monkeypatch)
    source.release = _release(
        title="OK Computer OKNOTOK",
        media=[
            {
                "position": 1,
                "tracks": [
                    {"position": 2, "title": "Paranoid Android (Remastered)"},
                    {"position": 6, "title": "Karma Police"},
                ],
            }
        ],
    )
    before = await _album(sid)
    # "Leave my tags alone": suggestions only, identity among them.
    assert (await _rules(owner, start="leave"))["start"] == "leave"
    await _looked_up()
    assert await _album(sid) == before
    listed = (await owner.get(f"{API}/suggestions")).json()
    by_field = {item["field"]: item for item in listed["items"]}
    # (The date isn't offered: the tags have the one MusicBrainz has.)
    assert set(by_field) == {"genres", "labels", "release_types", "identity"}
    assert by_field["labels"]["value"] == {"label": "Parlophone"}
    assert by_field["labels"]["title"] == "OK Computer" and by_field["labels"]["by"] is None
    assert by_field["labels"]["artist"] == "Radiohead"
    # Identity: one suggestion for the whole album, with what differs.
    assert by_field["identity"]["value"] == {
        "title": "OK Computer OKNOTOK",
        "tracks": [[1, 2, "Paranoid Android (Remastered)"]],
    }
    assert by_field["identity"]["was"] == {
        "title": "OK Computer",
        "tracks": [[1, 2, "Paranoid Android"]],
    }

    # They come in groups that can be decided as one: what only adds first.
    assert {f: by_field[f]["change"] for f in by_field} == {
        "labels": "adds", "release_types": "adds", "genres": "changes", "identity": "changes",
    }  # fmt: skip
    groups = (await owner.get(f"{API}/suggestions/groups")).json()
    assert [(g["field"], g["change"], g["peer"], g["by"], g["count"]) for g in groups] == [
        ("labels", "adds", 0, None, 1),
        ("release_types", "adds", 0, None, 1),
        ("genres", "changes", 0, None, 1),
        ("identity", "changes", 0, None, 1),
    ]
    assert groups[0]["examples"][0]["title"] == "OK Computer"
    only = await owner.get(f"{API}/suggestions", params={"change": "adds", "peer": 0})
    assert sorted(i["field"] for i in only.json()["items"]) == ["labels", "release_types"]
    assert (await owner.get(f"{API}/suggestions", params={"peer": 99})).json()["total"] == 0

    accept = {"ids": [by_field["labels"]["id"], by_field["identity"]["id"]], "accept": True}
    done = await owner.post(f"{API}/suggestions/decide", json=accept, headers=CSRF)
    assert done.status_code == 200, done.text
    assert done.json()["open"] == {"genres": 1, "release_types": 1}
    refuse = {"field": "genres", "accept": False}
    assert (
        await owner.post(f"{API}/suggestions/decide", json=refuse, headers=CSRF)
    ).status_code == 200

    async def titles() -> list[str]:
        async with get_sessionmaker()() as db:
            return sorted(
                await db.scalars(
                    select(Track.title).where(
                        Track.library_id == sid, Track.album_rating_key == before["key"]
                    )
                )
            )

    # The accepted ones are applied (in the database only), and still are after a scan
    # built the library from the tags again; the refused one isn't offered again.
    for _ in range(2):
        album = await _album(sid, "OK Computer OKNOTOK")
        assert album["label"] == "Parlophone" and album["key"] == before["key"]
        assert album["genres"] == before["genres"] and album["kind"] == "Album"
        assert await titles() == ["Karma Police", "Paranoid Android (Remastered)"]
        await _retaken()
    left = (await owner.get(f"{API}/suggestions")).json()
    assert [item["field"] for item in left["items"]] == ["release_types"]
    async with get_sessionmaker()() as db:
        tags = list(await db.scalars(select(MediaFile.tags).where(MediaFile.library_id == sid)))
        assert "OK Computer OKNOTOK" not in json.dumps(tags)

    # A whole group is accepted as one: everything that only adds.
    adds = {"change": "adds", "accept": True}
    done = await owner.post(f"{API}/suggestions/decide", json=adds, headers=CSRF)
    assert done.status_code == 200 and done.json()["open"] == {}
    assert (await _album(sid, "OK Computer OKNOTOK"))["kind"] == "Live"
    nothing = await owner.post(f"{API}/suggestions/decide", json={"accept": True}, headers=CSRF)
    assert nothing.status_code == 422

    # With the default rules, identity isn't even suggested.
    await _rules(owner, start="add")
    left = (await owner.get(f"{API}/suggestions")).json()
    assert all(item["field"] != "identity" for item in left["items"])


# --- giving ---------------------------------------------------------------------------------


async def _cover_ofs(sid: int) -> dict[str, tuple[str | None, str | None]]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            select(Track.title, Track.cover_of_tag, Track.cover_of).where(Track.library_id == sid)
        )
        return {title: (tag, shown) for title, tag, shown in rows}


async def test_whose_song_a_cover_is_goes_by_the_rules_too(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    from mutagen.flac import FLAC

    # One file's tag says whose song it is; Cover songs found both to be covers.
    tagged = FLAC(folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac")
    tagged["originalartist"] = "A Band I Tagged"
    tagged.save()
    owner, mine, sid = await _library(app, plex, folder)
    assert (await _cover_ofs(sid))["Karma Police"] == ("A Band I Tagged", "A Band I Tagged")
    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        for title, artist in (("paranoid android", "Black Sabbath"), ("karma police", "Beatles")):
            db.add(
                SongCover(
                    artist_key="radiohead", title_norm=title, status="cover",
                    original_artist=artist, original_title=title.title(),
                    original_url="https://secondhandsongs.com/performance/1",
                    source="secondhandsongs", tried="secondhandsongs", requests=0, checked_at=now,
                )
            )  # fmt: skip
        await db.commit()

    # Fill blanks (the start): the lookup where the tag says nothing; a tag stays.
    await _retaken()
    shown = await _cover_ofs(sid)
    assert shown["Paranoid Android"] == (None, "Black Sabbath")
    assert shown["Karma Police"] == ("A Band I Tagged", "A Band I Tagged")
    assert shown["Glory Box"] == (None, None)
    said = (await owner.get(API)).json()
    assert said["own"]["original_artists"] == "fill"
    assert said["friends"]["original_artists"] == "suggest"
    assert said["applied"]["original_artists"] == 1
    listed = (
        await owner.get(f"/api/libraries/{mine}/library/tracks", params={"covers": "only"})
    ).json()
    assert {t["title"]: t["cover_of"]["artist"] for t in listed["items"]} == {
        "Paranoid Android": "Black Sabbath",
        "Karma Police": "A Band I Tagged",
    }

    # Replace: the lookup wins over the tag.
    said = await _rules(owner, own={"original_artists": "replace"})
    assert said["start"] == "custom"
    assert (await _cover_ofs(sid))["Karma Police"] == ("A Band I Tagged", "Beatles")
    assert (await owner.get(API)).json()["applied"]["original_artists"] == 2

    # Suggest: as the tags have it, with the lookups offered a track at a time.
    await _rules(owner, own={"original_artists": "suggest"})
    shown = await _cover_ofs(sid)
    assert shown["Paranoid Android"][1] is None and shown["Karma Police"][1] == "A Band I Tagged"
    offered = (await owner.get(f"{API}/suggestions", params={"field": "original_artists"})).json()[
        "items"
    ]
    by_title = {item["title"]: item for item in offered}
    assert set(by_title) == {"Paranoid Android", "Karma Police"}
    blank, differs = by_title["Paranoid Android"], by_title["Karma Police"]
    assert (blank["kind"], blank["artist"], blank["change"]) == ("track", "Radiohead", "adds")
    assert blank["value"] == {"artist": "Black Sabbath"} and blank["was"] == {"artist": None}
    assert differs["change"] == "changes" and differs["was"] == {"artist": "A Band I Tagged"}
    # (A track stays a cover while its original artist waits: only the name does.)
    listed = (
        await owner.get(f"/api/libraries/{mine}/library/tracks", params={"covers": "only"})
    ).json()
    assert {t["title"]: t["cover_of"]["artist"] for t in listed["items"]} == {
        "Paranoid Android": None,
        "Karma Police": "A Band I Tagged",
    }
    done = await owner.post(
        f"{API}/suggestions/decide", json={"ids": [blank["id"]], "accept": True}, headers=CSRF
    )
    assert done.status_code == 200, done.text
    shown = await _cover_ofs(sid)
    assert shown["Paranoid Android"][1] == "Black Sabbath"
    assert shown["Karma Police"][1] == "A Band I Tagged"

    # Never: the tags alone (an accepted suggestion stays, as an album's does).
    await _rules(owner, own={"original_artists": "never"})
    shown = await _cover_ofs(sid)
    assert shown["Karma Police"][1] == "A Band I Tagged"
    assert shown["Paranoid Android"][1] == "Black Sabbath"
    # A cover marked by hand is the owner's own word, whatever the rule.
    async with get_sessionmaker()() as db:
        cover = await db.scalar(select(SongCover).where(SongCover.title_norm == "karma police"))
        assert cover is not None
        cover.source, cover.original_artist = "manual", "Easy Star All-Stars"
        await db.commit()
        await take_in.covers_everywhere(db)
    assert (await _cover_ofs(sid))["Karma Police"][1] == "Easy Star All-Stars"
    assert (await owner.get(API)).json()["applied"]["original_artists"] == 2


def test_rules_kept_before_a_field_was_there_stay_the_starting_point_they_were() -> None:
    keep = claims.STARTS["keep"]
    old = {
        source: {k: v for k, v in keep[source].items() if k != "original_artists"}
        for source in claims.SOURCES
    }
    read = claims.Rules(claims._read(old, "own"), claims._read(old, "friends"))
    assert read.start == "keep" and read.own["original_artists"] == "replace"
    custom = {"own": old["own"] | {"labels": "never"}}
    assert claims._read(custom, "own")["original_artists"] == "fill"


async def test_a_paired_server_is_given_signed_packs_of_what_was_fetched_here(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    await _looked_up()
    away, peer = await _pair(owner, plex)
    now = dt.datetime.now(dt.UTC)
    other = "99999999-9999-4999-8999-999999999999"
    async with get_sessionmaker()() as db:
        db.add(ArtistArea(key=f"mbid:{RADIOHEAD}", country_code="GB", checked_at=now))
        db.add(BandMembers(mbid=RADIOHEAD, is_group=True, checked_at=now, members=[
            {"mbid": THOM, "name": "Thom Yorke", "instruments": ["lead vocals"], "begin": "1985",
             "end": None, "current": True, "founder": False, "bio": "A long text", "photo": True},
        ]))  # fmt: skip
        # (What another server passed on isn't this server's to give.)
        db.add(ArtistArea(key=f"mbid:{other}", country_code="SE", checked_at=now, peer_id=peer))
        await db.commit()

    got = await away.ask("GET", "/federation/claims/summary")
    assert got.status_code == 200, got.text
    said = got.json()
    bits = base64.b64decode(said["bits"])
    keys = [f"release/{RELEASE}", f"country/{RADIOHEAD}", f"members/{RADIOHEAD}"]
    assert said["count"] == 3 and all(metadata.may_hold(bits, said["hashes"], k) for k in keys)
    assert not metadata.may_hold(bits, said["hashes"], f"country/{other}")
    again = await away.client.get(
        f"/federation/claims/summary?known={said['version']}",
        headers=signing.sign(
            away.private, away.id, method="GET", path="/federation/claims/summary",
            query=f"known={said['version']}", to=signing.key_id(away.home or b""),
        ),
    )  # fmt: skip
    assert again.json() == {"version": said["version"], "same": True}

    got = await away.ask("POST", "/federation/claims", {"keys": [*keys, f"country/{other}"]})
    assert got.status_code == 200, got.text
    body, signature = got.json()["pack"], got.json()["signature"]
    assert away.home is not None
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    Ed25519PublicKey.from_public_bytes(away.home).verify(
        signing.unb64(signature), metadata.SIGNS + body.encode()
    )
    pack = json.loads(body)
    assert pack["from"] == signing.key_id(away.home)
    given = {claim["key"]: claim for claim in pack["claims"]}
    assert sorted(given) == sorted(keys)
    assert given[f"country/{RADIOHEAD}"]["value"] == {"code": "GB"}
    assert given[f"country/{RADIOHEAD}"]["asked"] == f"{MB}/artist/{RADIOHEAD}"
    (member,) = given[f"members/{RADIOHEAD}"]["value"]["members"]
    assert member["name"] == "Thom Yorke" and "bio" not in member  # (only MusicBrainz's part)
    assert given[f"release/{RELEASE}"]["value"]["label"] == "Parlophone"
    assert len(given[f"release/{RELEASE}"]["raw"]) == 64
    # Only a paired server is answered.
    assert (await owner.get("/federation/claims/summary")).status_code == 401


# --- taking ---------------------------------------------------------------------------------


class Friend:
    """Away's metadata, as it gives it to the app."""

    def __init__(self, away: Away, plex: FakePlex) -> None:
        self.away = away
        self.values: dict[str, dict[str, Any]] = {
            f"release/{RELEASE}": claims.release_value(_release()),
            f"country/{RADIOHEAD}": {"code": "GB"},
            f"members/{RADIOHEAD}": claims.members_value(_band()),
        }
        self.packs = 0
        self.change: Any = None  # a test's own way of spoiling a pack
        self.sign_with = away.private
        at = away.address
        plex.router.get(url__startswith=f"{at}/federation/claims/summary").mock(
            side_effect=self._summary
        )
        plex.router.post(f"{at}/federation/claims").mock(side_effect=self._pack)

    def _summary(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        bits = metadata.summarise(list(self.values))
        return httpx.Response(
            200,
            json={
                "version": "a" * 64,
                "same": False,
                "count": len(self.values),
                "hashes": metadata.HASHES,
                "bits": base64.b64encode(bits).decode(),
            },
        )

    def _pack(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        self.packs += 1
        pack: dict[str, Any] = {
            "from": self.away.id,
            "made": dt.datetime.now(dt.UTC).isoformat(),
            "claims": [
                {
                    "key": key,
                    "value": self.values[key],
                    "asked": claims.asked(key),
                    "fetched": "2026-12-01T10:00:00+00:00",
                    "raw": None,
                }
                for key in json.loads(request.content)["keys"]
                if key in self.values
            ],
        }
        if self.change is not None:
            self.change(pack)
        body = json.dumps(pack, sort_keys=True, separators=(",", ":"))
        signature = signing.b64(self.sign_with.sign(metadata.SIGNS + body.encode()))
        return httpx.Response(200, json={"pack": body, "signature": signature})


async def _take(owner: httpx.AsyncClient, peer: int, on: bool = True) -> dict[str, Any]:
    put = await owner.put(f"{API}/servers/{peer}", json={"take": on}, headers=CSRF)
    assert put.status_code == 200, put.text
    return dict(put.json())


async def _taken() -> None:
    from humpback.worker import retake_metadata, take_metadata

    await take_metadata.func()
    await retake_metadata.func()


async def _state(peer: int) -> PeerMetadata:
    async with get_sessionmaker()() as db:
        row = await db.get(PeerMetadata, peer)
        assert row is not None
        return row


async def test_a_friends_answers_are_asked_for_before_the_source(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    source = Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    friend = Friend(away, plex)
    before = await _album(sid)

    # Nothing is taken until an admin says so.
    await _taken()
    assert friend.packs == 0
    (server,) = (await owner.get(API)).json()["servers"]
    assert (server["name"], server["take"], server["taken"]) == ("Away", False, 0)

    # A friend's answers start one step more careful than this server's own: offered.
    assert (await _take(owner, peer))["take"] is True
    await _taken()
    assert friend.packs == 1 and (await _state(peer)).taken == 3
    assert await _album(sid) == before
    listed = (await owner.get(f"{API}/suggestions")).json()["items"]
    assert {item["by"] for item in listed} == {"Away"}
    assert {item["field"] for item in listed} == {
        "labels", "release_types", "genres", "countries", "band_members",
    }  # fmt: skip
    async with get_sessionmaker()() as db:
        assert await db.get(ArtistArea, f"mbid:{RADIOHEAD}") is None
        (kept,) = await db.scalars(select(ClaimPack))
        assert kept.peer_id == peer and kept.claims == 3 and not kept.flagged
        assert {c.pack for c in await db.scalars(select(Claim))} == {kept.hash}
    # (While they're only offered, this server still asks the source itself.)
    async with get_sessionmaker()() as db:
        assert await claims.to_look_up(db) == [RELEASE]

    # Used as they are: blanks are filled from the friend's answers, and the source isn't
    # asked about what the friend answered.
    friends = dict.fromkeys((*claims.ALBUM_FIELDS, *claims.LOOKUP_FIELDS), "fill")
    await _rules(owner, friends=friends)
    album = await _album(sid)
    assert (album["kind"], album["label"]) == ("Live", "Parlophone")
    assert album["genres"] == before["genres"]
    async with get_sessionmaker()() as db:
        area = await db.get(ArtistArea, f"mbid:{RADIOHEAD}")
        band = await db.get(BandMembers, RADIOHEAD)
        assert area is not None and (area.country_code, area.peer_id) == ("GB", peer)
        assert band is not None and band.peer_id == peer and band.members[0]["name"] == "Thom Yorke"
        assert await claims.to_look_up(db) == []
    checked = list(source.asked)  # (one of the friend's answers was checked, no more)
    assert len(checked) == 1
    await _looked_up()
    assert source.asked == checked
    # It isn't asked for again either.
    await _taken()
    assert friend.packs == 1

    # Not taking it any more takes out everything it gave.
    assert (await _take(owner, peer, on=False))["taken"] == 0
    await _retaken()
    assert await _album(sid) == before
    async with get_sessionmaker()() as db:
        assert await db.get(ArtistArea, f"mbid:{RADIOHEAD}") is None
        assert await db.get(BandMembers, RADIOHEAD) is None
        assert await db.scalar(select(func.count()).select_from(Claim)) == 0
        assert await db.scalar(select(func.count()).select_from(ClaimPack)) == 0


async def test_a_server_that_alters_what_the_source_says_is_caught(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    source = Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    friend = Friend(away, plex)
    friend.values[f"release/{RELEASE}"]["label"] = "A Label of Its Own"
    friend.values[f"country/{RADIOHEAD}"] = {"code": "SE"}
    friend.values[f"members/{RADIOHEAD}"]["members"][0]["mbid"] = RELEASE
    await _rules(
        owner, friends=dict.fromkeys((*claims.ALBUM_FIELDS, *claims.LOOKUP_FIELDS), "fill")
    )
    await _take(owner, peer)
    from humpback.worker import take_metadata

    # The first answers come, and one of them is checked against MusicBrainz: it doesn't
    # match. Once isn't proof (the source may have been edited since): the rest are checked.
    await take_metadata.func()
    state = await _state(peer)
    assert (state.taken, state.checked, state.mismatches) == (3, 1, 1)
    assert state.stopped_at is None and len(state.evidence) == 1
    async with get_sessionmaker()() as db:
        assert (
            await db.scalar(select(func.count()).select_from(Claim).where(Claim.spot == "due")) == 2
        )

    # They don't match either: the server is stopped. Nothing more is taken from it, but
    # nothing it gave is taken out: that's for the admin to look at and decide.
    await take_metadata.func()
    state = await _state(peer)
    assert (state.checked, state.mismatches, state.taken) == (3, 3, 3)
    assert state.stopped_at is not None and state.kept_at is None
    assert "Nothing more is taken" in (state.problem or "")
    await _retaken()
    async with get_sessionmaker()() as db:
        assert sorted(str(p) for p in await db.scalars(select(Claim.peer_id))) == sorted(
            ["None", str(peer), str(peer), str(peer)]
        )
        # An answer that didn't match isn't used: MusicBrainz's own is, as this server's.
        area = await db.get(ArtistArea, f"mbid:{RADIOHEAD}")
        assert area is not None and (area.country_code, area.peer_id) == ("GB", None)
        assert await db.get(BandMembers, RADIOHEAD) is None
        (kept,) = await db.scalars(select(ClaimPack))
        assert kept.flagged and "A Label of Its Own" in kept.body
    assert (await _album(sid))["label"] == "Parlophone"
    (server,) = (await owner.get(API)).json()["servers"]
    assert server["stopped_at"] and server["mismatches"] == 3 and server["taken"] == 3
    assert server["answers"]["release"] == {
        "ok": 0,
        "near": 0,
        "mismatch": 1,
        "due": 0,
        "unchecked": 0,
    }
    packs = friend.packs
    await take_metadata.func()
    assert friend.packs == packs

    # What it said beside what MusicBrainz says, by the album's and the artist's names.
    listed = (await owner.get(f"{API}/servers/{peer}/mismatches")).json()
    assert listed["total"] == 3
    by_key = {item["key"]: item for item in listed["items"]}
    release = by_key[f"release/{RELEASE}"]
    assert (release["artist"], release["title"]) == ("Radiohead", "OK Computer")
    assert (release["said"]["label"], release["found"]["label"]) == (
        "A Label of Its Own",
        "Parlophone",
    )
    country = by_key[f"country/{RADIOHEAD}"]
    assert (country["title"], country["said"], country["found"]) == (
        "Radiohead",
        {"code": "SE"},
        {"code": "GB"},
    )
    assert len(release["pack"]) == 64

    # The admin keeps what's there: it stays, and still nothing more is taken.
    decide = f"{API}/servers/{peer}/decide"
    kept_now = await owner.post(decide, json={"keep": True}, headers=CSRF)
    assert kept_now.status_code == 200 and kept_now.json()["kept_at"]
    assert kept_now.json()["stopped_at"] and kept_now.json()["taken"] == 3
    await take_metadata.func()
    assert friend.packs == packs
    # Or removes it: everything it gave goes (the pack it signed stays, as evidence).
    gone = await owner.post(decide, json={"keep": False}, headers=CSRF)
    assert gone.status_code == 200 and gone.json()["taken"] == 0 and not gone.json()["kept_at"]
    await _retaken()
    async with get_sessionmaker()() as db:
        assert list(await db.scalars(select(Claim.peer_id))) == [None]  # this server's own
        assert await db.scalar(select(func.count()).select_from(MetadataSuggestion)) == 0
        (kept,) = await db.scalars(select(ClaimPack))
        assert kept.flagged
    assert (await _album(sid))["label"] == "Parlophone"
    # Turning it on again is a fresh start.
    again = await _take(owner, peer)
    assert again["stopped_at"] is None and again["mismatches"] == 0
    assert len(source.asked) == 3


async def test_everything_a_server_gave_can_be_checked_at_once(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from humpback.worker import check_metadata, take_metadata

    owner, _, sid = await _library(app, plex, folder)
    source = Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    friend = Friend(away, plex)
    friend.values[f"release/{RELEASE}"]["label"] = "A Label of Its Own"
    await _rules(
        owner, friends=dict.fromkeys((*claims.ALBUM_FIELDS, *claims.LOOKUP_FIELDS), "fill")
    )
    await _take(owner, peer)
    await take_metadata.func()
    assert (await _state(peer)).checked == 1

    # Nobody goes through it by eye: the rest is asked of MusicBrainz, in the background.
    asked = await owner.post(f"{API}/servers/{peer}/check", headers=CSRF)
    assert asked.status_code == 200, asked.text
    assert sum(kind["due"] for kind in asked.json()["answers"].values()) == 2
    await check_metadata.func()
    await _retaken()
    (server,) = (await owner.get(API)).json()["servers"]
    assert (server["checked"], server["mismatches"], server["stopped_at"]) == (3, 1, None)
    assert server["answers"] == {
        "release": {"ok": 0, "near": 0, "mismatch": 1, "due": 0, "unchecked": 0},
        "country": {"ok": 1, "near": 0, "mismatch": 0, "due": 0, "unchecked": 0},
        "members": {"ok": 1, "near": 0, "mismatch": 0, "due": 0, "unchecked": 0},
        "cover": {"ok": 0, "near": 0, "mismatch": 0, "due": 0, "unchecked": 0},
    }
    assert len(source.asked) == 3
    # The one that differed is the only thing to look at, and it's put right already.
    (item,) = (await owner.get(f"{API}/servers/{peer}/mismatches")).json()["items"]
    assert (item["said"]["label"], item["found"]["label"]) == ("A Label of Its Own", "Parlophone")
    assert (await _album(sid))["label"] == "Parlophone"
    async with get_sessionmaker()() as db:
        area = await db.get(ArtistArea, f"mbid:{RADIOHEAD}")
        assert area is not None and (area.country_code, area.peer_id) == ("GB", peer)


async def test_an_honest_servers_answers_check_out(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    Friend(away, plex)
    await _take(owner, peer)
    from humpback.worker import take_metadata

    await take_metadata.func()
    state = await _state(peer)
    assert (state.taken, state.checked, state.mismatches) == (3, 1, 0)
    async with get_sessionmaker()() as db:
        spots = sorted(str(s) for s in await db.scalars(select(Claim.spot)))
        assert spots == ["None", "None", "ok"]


@pytest.mark.parametrize(
    "spoil",
    ["unsigned", "another key", "extra field", "not asked for", "another address", "too long"],
)
async def test_a_pack_that_isnt_as_it_should_be_is_refused_whole(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    spoil: str,
) -> None:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    owner, _, _ = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    friend = Friend(away, plex)

    def change(pack: dict[str, Any]) -> None:
        first = pack["claims"][0]
        if spoil == "extra field":
            first["value"] = first["value"] | {"html": "<img src=x>"}
        elif spoil == "not asked for":
            first["key"] = "country/99999999-9999-4999-8999-999999999999"
        elif spoil == "another address":
            first["asked"] = "https://tracker.example/pixel"
        elif spoil == "too long":
            first["value"] = {"code": "GBR"}
        elif spoil == "another key":
            pack["from"] = "0" * 16

    if spoil == "unsigned":
        friend.sign_with = Ed25519PrivateKey.generate()
    else:
        friend.change = change
        # (So the first claim is the country, whichever comes first.)
        friend.values = {f"country/{RADIOHEAD}": {"code": "GB"}}
    await _take(owner, peer)
    await _taken()
    state = await _state(peer)
    assert state.taken == 0 and state.problem and "Away gave metadata" in state.problem
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(Claim)) == 0
        assert await db.scalar(select(func.count()).select_from(ClaimPack)) == 0


async def test_ending_a_pairing_takes_out_what_it_gave(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, sid = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    Friend(away, plex)
    before = await _album(sid)
    await _rules(
        owner, friends=dict.fromkeys((*claims.ALBUM_FIELDS, *claims.LOOKUP_FIELDS), "fill")
    )
    await _take(owner, peer)
    await _taken()
    assert (await _album(sid))["label"] == "Parlophone"
    assert (await owner.delete(f"{PAIRINGS}/pairings/{peer}", headers=CSRF)).status_code == 204
    await _retaken()
    assert await _album(sid) == before
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(Claim)) == 0
        assert await db.get(ArtistArea, f"mbid:{RADIOHEAD}") is None
    assert take_in.OPEN == "open"


REC = "10000000-0000-4000-8000-000000000001"
SONG = "30000000-0000-4000-8000-000000000001"
SABBATH = "5182c1d9-c7d2-4dad-afa0-ccfeada921a8"
PINK = "83d91898-7763-47d7-b03b-b92132375c47"


def _a_cover(**changes: Any) -> dict[str, Any]:
    return {
        "cover": True, "work": SONG, "title": "Paranoid", "artist": SABBATH,
        "name": "Black Sabbath", "by": [{"mbid": SABBATH, "name": "Black Sabbath", "count": 4}],
    } | changes  # fmt: skip


def test_a_cover_claim_names_one_of_those_who_recorded_the_song() -> None:
    key = f"cover/{REC}"
    assert metadata.clean(key, _a_cover()) == _a_cover()
    assert metadata.clean(key, _a_cover(artist=None, name=None))["artist"] is None
    for wrong in (
        _a_cover(artist=PINK),  # not among those it lists
        _a_cover(name=None),
        _a_cover(cover=False),
        _a_cover(artist="Black Sabbath"),  # a name where the ID goes
        _a_cover(extra=1),
    ):
        with pytest.raises(ValueError, match="cover/"):
            metadata.clean(key, wrong)
    # What the source says: the same song, and the artist among those who recorded it as
    # their own (which of them is the original is the server's word).
    found = _a_cover(
        artist=None, name=None,
        by=[{"mbid": PINK, "name": "Pink", "count": 9}, *_a_cover()["by"]],
    )  # fmt: skip
    assert metadata.same(key, _a_cover(), found)
    assert metadata.same(key, _a_cover(artist=PINK, name="Pink"), found)
    assert not metadata.same(key, _a_cover(), found | {"by": found["by"][:1]})
    assert not metadata.same(key, _a_cover(), found | {"work": RELEASE})
    assert not metadata.same(key, _a_cover(), found | {"cover": False})
    # MusicBrainz's own answers, read: covers of the song aren't its own recordings.
    recording = {"relations": [
        {"type": "performance", "attributes": ["cover"], "work": {"id": SONG, "title": "Paranoid"}}
    ]}  # fmt: skip
    theirs = [{"artist": {"id": SABBATH, "name": "Black Sabbath"}}]
    work = {"relations": [
        {"type": "performance", "attributes": [], "recording": {"artist-credit": theirs}},
        {"type": "performance", "attributes": ["live"], "recording": {"artist-credit": theirs}},
        {"type": "performance", "attributes": ["cover"], "recording": {
            "artist-credit": [{"artist": {"id": PINK, "name": "Pink"}}]}},
        {"type": "composer", "artist": {"id": PINK}},
    ]}  # fmt: skip
    value = claims.cover_value(recording, work)
    assert value == _a_cover(
        artist=None, name=None, by=[{"mbid": SABBATH, "name": "Black Sabbath", "count": 2}]
    )
    assert claims.named(value, name="black  sabbath") == SABBATH
    assert claims.named(value, name="Pink") is None
    assert claims.cover_value({"relations": []}, None)["cover"] is None


async def test_whose_song_a_cover_is_goes_between_servers_by_id(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from mutagen.flac import FLAC

    # The file says which recording it is; nothing here says whose song.
    tagged = FLAC(folder / "Radiohead" / "OK Computer" / "02 Paranoid Android.flac")
    tagged["musicbrainz_trackid"] = REC
    tagged.save()
    owner, mine, sid = await _library(app, plex, folder)
    source = Source(plex, monkeypatch)
    source.others = {
        f"/recording/{REC}": {"relations": [
            {"type": "performance", "attributes": ["cover"],
             "work": {"id": SONG, "title": "Paranoid"}},
        ]},
        f"/work/{SONG}": {"relations": [
            {"type": "performance", "attributes": [], "recording": {
                "artist-credit": [{"artist": {"id": SABBATH, "name": "Black Sabbath"}}]}},
        ]},
    }  # fmt: skip
    away, peer = await _pair(owner, plex)
    friend = Friend(away, plex)
    friend.values = {f"cover/{REC}": _a_cover()}
    async with get_sessionmaker()() as db:
        assert f"cover/{REC}" in await metadata.wanted(db)

    # A friend's answer starts as a suggestion, with the artist's ID beside the name.
    await _take(owner, peer)
    await _taken()
    assert friend.packs == 1 and (await _state(peer)).taken == 1
    assert (await _cover_ofs(sid))["Paranoid Android"] == (None, None)
    (offered,) = (
        await owner.get(f"{API}/suggestions", params={"field": "original_artists"})
    ).json()["items"]
    assert (offered["title"], offered["by"]) == ("Paranoid Android", "Away")
    assert offered["value"] == {"artist": "Black Sabbath", "mbid": SABBATH}
    # (A server's first answer is checked against MusicBrainz: the song, and that the
    # artist has recorded it as their own.)
    assert f"/ws/2/work/{SONG}" in source.asked
    state = await _state(peer)
    assert (state.checked, state.mismatches) == (1, 0)
    async with get_sessionmaker()() as db:
        assert f"cover/{REC}" not in await metadata.wanted(db)

    # Fill blanks: it's shown, as this server's own lookups would be.
    await _rules(owner, friends={"original_artists": "fill"})
    assert (await _cover_ofs(sid))["Paranoid Android"] == (None, "Black Sabbath")
    async with get_sessionmaker()() as db:
        ids = await db.execute(
            select(Track.cover_of_mbid).where(
                Track.library_id == sid, Track.title == "Paranoid Android"
            )
        )
        assert [row[0] for row in ids] == [SABBATH]  # (the name and the ID, both)
    listed = (
        await owner.get(f"/api/libraries/{mine}/library/tracks", params={"covers": "only"})
    ).json()
    assert [t["title"] for t in listed["items"]] == ["Paranoid Android"]

    # This server's own answer comes first: that it's the artist's own song stands.
    async with get_sessionmaker()() as db:
        db.add(
            SongCover(
                artist_key="radiohead", title_norm="paranoid android", status="original",
                source="secondhandsongs", tried="secondhandsongs", requests=0,
                checked_at=dt.datetime.now(dt.UTC),
            )
        )  # fmt: skip
        await db.commit()
    await _retaken()
    assert (await _cover_ofs(sid))["Paranoid Android"] == (None, None)

    # Not taking the server's metadata takes its answers out.
    async with get_sessionmaker()() as db:
        await db.execute(delete(SongCover))
        await db.commit()
    await _retaken()
    assert (await _cover_ofs(sid))["Paranoid Android"][1] == "Black Sabbath"
    await _take(owner, peer, on=False)
    await _retaken()
    assert (await _cover_ofs(sid))["Paranoid Android"] == (None, None)


# --- passing on -----------------------------------------------------------------------------


def _made_by(private: Any, values: dict[str, dict[str, Any]], made: dt.datetime) -> tuple[str, str]:
    """A pack of `values` as the server with that key made and signed it."""
    from cryptography.hazmat.primitives import serialization

    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    body = json.dumps(
        {
            "from": signing.key_id(public),
            "made": made.isoformat(),
            "claims": [
                {"key": key, "value": value, "asked": claims.asked(key),
                 "fetched": "2026-12-01T10:00:00+00:00", "raw": None}
                for key, value in values.items()
            ],
        },
        sort_keys=True,
        separators=(",", ":"),
    )  # fmt: skip
    return body, signing.b64(private.sign(metadata.SIGNS + body.encode()))


class Passing(Friend):
    """Away with nothing of its own on Radiohead's country: it passes on what a third
    server made, saying since when it has had it."""

    def __init__(self, away: Away, plex: FakePlex, had_for: dt.timedelta) -> None:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        super().__init__(away, plex)
        self.key = f"country/{RADIOHEAD}"
        self.own = {k: v for k, v in self.values.items() if k != self.key}
        self.maker = Ed25519PrivateKey.generate()
        self.public = self.maker.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        now = dt.datetime.now(dt.UTC)
        self.since = now - had_for
        self.body, self.signature = _made_by(
            self.maker, {self.key: {"code": "GB"}}, now - dt.timedelta(days=90)
        )
        self.asked_held: list[Any] = []
        self.spoil = ""

    def _pack(self, request: httpx.Request) -> httpx.Response:
        asked = json.loads(request.content)
        self.asked_held.append(asked.get("held"))
        self.values = self.own
        answer = super()._pack(request)
        self.values = self.own | {self.key: {"code": "GB"}}  # (the summary has it)
        if not asked.get("held") or self.key not in asked["keys"]:
            return answer
        out = answer.json()
        named = metadata.hashlib.sha256(self.body.encode()).hexdigest()
        signer = self.maker if self.spoil == "vouch" else self.away.private
        vouch = json.dumps(
            {"from": self.away.id, "made": dt.datetime.now(dt.UTC).isoformat(),
             "held": {named: self.since.isoformat()}},
            sort_keys=True, separators=(",", ":"),
        )  # fmt: skip
        signature = self.signature
        if self.spoil == "maker":  # signed by someone other than the key it comes with
            signature = signing.b64(self.away.private.sign(metadata.SIGNS + self.body.encode()))
        out |= {
            "passed": [
                {"pack": self.body, "signature": signature, "key": signing.b64(self.public)}
            ],
            "vouch": vouch,
            "vouch_signature": signing.b64(signer.sign(metadata.VOUCHES + vouch.encode())),
        }
        return httpx.Response(200, json=out)


async def test_what_a_friend_has_had_a_while_from_another_server_counts_as_its_own(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    friend = Passing(away, plex, dt.timedelta(days=31))
    await _take(owner, peer)
    await _taken()
    assert friend.asked_held and set(friend.asked_held) == {metadata.PASSED_DAYS}
    state = await _state(peer)
    assert state.problem is None, state.problem
    async with get_sessionmaker()() as db:
        claim = await db.scalar(select(Claim).where(Claim.key == friend.key))
        assert claim is not None and claim.peer_id == peer
        assert claim.maker == signing.key_id(friend.public) and claim.held_since == friend.since
        pack = await db.get(ClaimPack, claim.pack)
        assert pack is not None and pack.key_id == claim.maker and pack.peer_id == peer
        assert pack.public_key == signing.b64(friend.public) and pack.body == friend.body
        # Its own answers came as before, in its own pack.
        own = await db.scalar(select(Claim).where(Claim.key == f"release/{RELEASE}"))
        assert own is not None and own.maker is None and own.held_since is None
    # It's used as the friend's own answers are: offered, in the friend's name.
    listed = (await owner.get(f"{API}/suggestions")).json()["items"]
    assert ("countries", "Away") in {(item["field"], item["by"]) for item in listed}
    (server,) = (await owner.get(API)).json()["servers"]
    assert server["passed"] == 1 and server["taken"] == 3


@pytest.mark.parametrize("spoil", ["too new", "vouch", "maker"])
async def test_whats_passed_on_is_read_strictly(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    spoil: str,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    friend = Passing(away, plex, dt.timedelta(days=8 if spoil == "too new" else 31))
    friend.spoil = spoil
    await _take(owner, peer)
    await _taken()
    state = await _state(peer)
    assert state.taken == 0 and state.problem and "Away passed on metadata" in state.problem
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(Claim)) == 0


async def test_passing_on_can_be_turned_off(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _, _ = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    away, peer = await _pair(owner, plex)
    friend = Passing(away, plex, dt.timedelta(days=31))
    assert (await owner.get(API)).json()["passed_days"] == metadata.PASSED_DAYS
    put = await owner.put(f"{API}/passed", json={"days": 0}, headers=CSRF)
    assert put.status_code == 200 and put.json()["passed_days"] == 0
    await _take(owner, peer)
    await _taken()
    assert friend.asked_held and set(friend.asked_held) == {None}
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(Claim).where(Claim.key == friend.key)) is None
        assert await db.scalar(select(func.count()).select_from(Claim)) == 2


async def test_this_server_passes_on_what_it_has_had_long_enough(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )

    owner, _, _ = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    away, _ = await _pair(owner, plex)
    maker = Ed25519PrivateKey.generate()
    public = maker.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    now = dt.datetime.now(dt.UTC)
    old, new = "99999999-9999-4999-8999-999999999999", "88888888-8888-4888-8888-888888888888"
    packs = {}
    for mbid, days in ((old, 10), (new, 1)):
        body, signature = _made_by(
            maker, {f"country/{mbid}": {"code": "SE"}}, now - dt.timedelta(days=30)
        )
        packs[mbid] = (metadata.hashlib.sha256(body.encode()).hexdigest(), body, signature, days)
    async with get_sessionmaker()() as db:
        third = Peer(name="Third", address="https://third.example", key_id=signing.key_id(public),
                     public_key=signing.b64(public))  # fmt: skip
        db.add(third)
        await db.flush()
        db.add(PeerMetadata(peer_id=third.id, take=True))
        for mbid, (named, body, signature, days) in packs.items():
            db.add(ClaimPack(hash=named, peer_id=third.id, peer_name="Third", key_id=third.key_id,
                             public_key=third.public_key, signature=signature, body=body, claims=1,
                             received_at=now - dt.timedelta(days=days)))  # fmt: skip
            key = f"country/{mbid}"
            db.add(Claim(key=key, value={"code": "SE"}, asked=claims.asked(key),
                         fetched_at=now, peer_id=third.id, pack=named))  # fmt: skip
        await db.commit()
        third_id = third.id
    keys = [f"country/{old}", f"country/{new}"]

    # Not unless it's asked for; then only what has been here that long.
    plain = (await away.ask("POST", "/federation/claims", {"keys": keys})).json()
    assert "passed" not in plain and json.loads(plain["pack"])["claims"] == []
    summary = (await away.ask("GET", "/federation/claims/summary")).json()
    assert summary["count"] == 0
    got = (await away.ask("POST", "/federation/claims", {"keys": keys, "held": 7})).json()
    (passed,) = got["passed"]
    assert passed["pack"] == packs[old][1] and passed["key"] == signing.b64(public)
    Ed25519PublicKey.from_public_bytes(public).verify(
        signing.unb64(passed["signature"]), metadata.SIGNS + passed["pack"].encode()
    )
    assert away.home is not None
    Ed25519PublicKey.from_public_bytes(away.home).verify(
        signing.unb64(got["vouch_signature"]), metadata.VOUCHES + got["vouch"].encode()
    )
    held = json.loads(got["vouch"])["held"]
    assert list(held) == [packs[old][0]]
    assert abs(
        dt.datetime.fromisoformat(held[packs[old][0]]) - (now - dt.timedelta(days=10))
    ) < dt.timedelta(seconds=1)
    assert (
        len(
            (await away.ask("POST", "/federation/claims", {"keys": keys, "held": 1})).json()[
                "passed"
            ]
        )
        == 2
    )
    assert (
        "passed"
        not in (await away.ask("POST", "/federation/claims", {"keys": keys, "held": 30})).json()
    )

    # Not from a server this one has stopped taking from, nor a pack something was wrong in.
    async with get_sessionmaker()() as db:
        row = await db.get(PeerMetadata, third_id)
        assert row is not None
        row.stopped_at = now
        await db.commit()
    assert (
        "passed"
        not in (await away.ask("POST", "/federation/claims", {"keys": keys, "held": 7})).json()
    )


def test_a_text_tidied_at_the_source_since_is_still_the_same() -> None:
    close = metadata.close
    assert close("Dont Stop Me Now", "Don't Stop Me Now")  # an apostrophe
    assert close("Motorhead", "Motörhead") and close("Sigur Ros", "Sigur Rós")
    assert close("OK Computer", "ok  computer") and close("!!!", "!!!")
    assert close("Recieve the Signal", "Receive the Signal")  # a typo put right
    assert not close("Up", "Us") and not close("Help!", "Yelp!")  # too short to be a typo
    assert not close("OK Computer", "Kid A") and not close("Abbey Road", None)
    assert not close("The Bends", "The Bends (Deluxe Edition)")
    assert not close("!!!", "???")

    key = f"release/{RELEASE}"
    said = {
        "title": "Dont Look Back", "artist": "Bjork", "type": "Album",
        "first_released": "1997", "label": "One Little Indian",
        "genres": ["Art Pop", "electronic"], "tracks": [[1, 1, "Joga"], [1, 2, "Hunter"]],
    }  # fmt: skip
    found = said | {
        "title": "Don\u2019t Look Back", "artist": "Björk", "first_released": "1997-09-22",
        "genres": ["art pop", "trip hop"], "tracks": [[1, 1, "Jóga"], [1, 2, "Hunter"]],
    }  # fmt: skip
    assert metadata.same(key, said, found)
    # Close, but not right: it's "near", which nobody is stopped for.
    assert metadata.compare(key, said, found) == metadata.NEAR
    assert metadata.compare(key, said, dict(said)) == metadata.SAME
    assert metadata.compare(key, said, said | {"genres": ["Art Pop", "trip hop"]}) == metadata.SAME
    assert metadata.compare(key, said, said | {"title": "Homogenic"}) == metadata.DIFFERENT
    assert not metadata.same(key, said, found | {"first_released": "1998-09-22"})
    assert not metadata.same(key, said, found | {"type": "Single"})
    assert not metadata.same(key, said, found | {"tracks": [[1, 1, "Jóga"]]})
    assert not metadata.same(key, said, found | {"tracks": [[1, 1, "Jóga"], [1, 3, "Hunter"]]})
    assert not metadata.same(key, said, found | {"artist": "Bjørn"})


async def test_what_the_open_network_agrees_on_goes_by_its_own_rules(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from humpback.db.models import AgreedClaim

    owner, _, sid = await _library(app, plex, folder)
    Source(plex, monkeypatch)
    before = await _album(sid)
    now = (await owner.get(API)).json()
    # Offered, never put in, to start with; and only ever for what an album's tags hold.
    assert now["network"]["labels"] == "suggest" and now["network"]["identity"] == "never"
    assert now["choices"]["network"]["labels"] == ["never", "suggest", "fill"]
    assert now["choices"]["network"]["countries"] == ["never"]
    for bad in ({"labels": "replace"}, {"identity": "suggest"}, {"countries": "fill"}):
        refused = await owner.put(f"{API}/rules", json={"network": bad}, headers=CSRF)
        assert refused.status_code == 422
    async with get_sessionmaker()() as db:
        db.add(
            AgreedClaim(
                key=f"release/{RELEASE}", value=claims.release_value(_release()),
                fetched_at=dt.datetime.now(dt.UTC), servers=["a" * 32, "b" * 32, "c" * 32],
            )
        )  # fmt: skip
        await db.commit()
        # (Only offered: this server still asks the source itself.)
        assert await claims.to_look_up(db) == [RELEASE]
    await _retaken()
    assert await _album(sid) == before
    groups = (await owner.get(f"{API}/suggestions/groups")).json()
    assert {(g["field"], g["peer"], g["by"]) for g in groups} >= {
        ("labels", -1, "The open network")
    }
    assert all(g["peer"] == -1 for g in groups) and "identity" not in {g["field"] for g in groups}
    mine = await owner.get(f"{API}/suggestions", params={"peer": -1, "field": "labels"})
    assert mine.json()["total"] == 1 and mine.json()["items"][0]["by"] == "The open network"
    assert (await owner.get(f"{API}/suggestions", params={"peer": 0})).json()["total"] == 0

    # "Fill" puts in only what's established: what's merely agreed is still only offered.
    put = await _rules(owner, network={"labels": "fill"})
    assert put["network"]["labels"] == "fill" and put["start"] == "custom"
    assert (await _album(sid))["label"] == before["label"]
    mine = await owner.get(f"{API}/suggestions", params={"peer": -1, "field": "labels"})
    assert mine.json()["total"] == 1
    async with get_sessionmaker()() as db:
        assert await claims.to_look_up(db) == [RELEASE]
        row = await db.get(AgreedClaim, f"release/{RELEASE}")
        assert row is not None
        row.level = "established"
        await db.commit()
    # Established: put where the tags have nothing, and the source needn't be asked.
    await _retaken()
    assert (await _album(sid))["label"] == "Parlophone"
    async with get_sessionmaker()() as db:
        assert await claims.to_look_up(db) == []
    # The source's own answer takes its place once this server has it.
    put = await _rules(owner, network={"labels": "never", "genres": "never",
                                       "dates": "never", "release_types": "never"})  # fmt: skip
    assert (await _album(sid))["label"] == before["label"]
    assert (await owner.get(f"{API}/suggestions")).json()["total"] == 0
