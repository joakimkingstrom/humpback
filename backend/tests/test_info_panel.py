"""The info panel: what an album's files say (liner notes), MusicBrainz's credits for its
release, and the Tags tab's comparison with MusicBrainz."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

import tests.test_files
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_files
from tests.test_files import (  # noqa: F401 - fixtures
    OK_COMPUTER,
    RELEASE_ID,
    FakeMusicBrainz,
    make_audio,
    mb,
    tag_flac,
)

PLAIN = tests.test_files.mb_release


def _artist(kind: str, name: str, *attributes: str) -> dict[str, Any]:
    return {
        "type": kind,
        "target-type": "artist",
        "artist": {"name": name},
        "attributes": list(attributes),
    }


def credited_release() -> dict[str, Any]:
    """OK Computer with its credits: the release's producer, Paranoid Android's writers and
    players, and where it was recorded."""
    r = PLAIN()
    r["relations"] = [_artist("producer", "Nigel Godrich"), _artist("mastering", "Chris Blair")]
    android = r["media"][0]["tracks"][1]["recording"]
    android["isrcs"] = ["GBAYE9700120"]
    android["relations"] = [
        {
            "type": "performance",
            "target-type": "work",
            "work": {
                "title": "Paranoid Android",
                "relations": [
                    _artist("composer", "Thom Yorke"),
                    _artist("composer", "Jonny Greenwood"),
                    _artist("lyricist", "Thom Yorke"),
                ],
            },
        },
        _artist("vocal", "Thom Yorke", "lead vocals"),
        _artist("instrument", "Thom Yorke", "guitar"),
        _artist("instrument", "Jonny Greenwood", "guitar", "additional"),
        _artist("instrument", "Ed O'Brien", "guitar"),
        _artist("instrument", "Colin Greenwood", "bass guitar"),
        _artist("mix", "Nigel Godrich"),
        {
            "type": "recorded at",
            "target-type": "place",
            "place": {"name": "St Catherine's Court", "area": {"name": "Bath"}},
        },
    ]
    return r


def test_credits_from_a_release() -> None:
    from humpback.liner_notes import Credit, release_credits, with_release

    credits = release_credits(credited_release())
    assert credits.credits == [
        Credit("Produced by", ["Nigel Godrich"]),
        Credit("Mastered by", ["Chris Blair"]),
    ]
    android = credits.of("00000000-0000-4000-8000-000000000002")
    assert android.credits == [
        Credit("Written by", ["Thom Yorke", "Jonny Greenwood"]),
        Credit("Lyrics by", ["Thom Yorke"]),
        Credit("Mixed by", ["Nigel Godrich"]),
    ]
    # Who played what: each person once, those who played the same together.
    assert android.played_by == [
        Credit("Lead vocals, guitar", ["Thom Yorke"]),
        Credit("Guitar", ["Jonny Greenwood", "Ed O'Brien"]),
        Credit("Bass guitar", ["Colin Greenwood"]),
    ]
    assert android.recorded_at == ["St Catherine's Court, Bath"]
    assert android.isrcs == ["GBAYE9700120"]
    # A track has the release's credits for the roles it has none of.
    whole = with_release(android, credits)
    assert [c.role for c in whole.credits] == [
        "Written by", "Lyrics by", "Produced by", "Mixed by", "Mastered by",
    ]  # fmt: skip
    karma = with_release(credits.of("00000000-0000-4000-8000-000000000006"), credits)
    assert karma.credits == credits.credits and karma.played_by == []


@pytest.fixture
def liner_music(tmp_path: Path) -> Path:
    """OK Computer's two tracks: Paranoid Android with its credits and release in its tags,
    Karma Police with a wrong title and only the release."""
    root = tmp_path / "music"
    make_audio(root / "300.flac")
    tag_flac(
        root / "300.flac",
        title="Paranoid Android",
        tracknumber="2/12",
        composer="Thom Yorke; Jonny Greenwood",
        label="Parlophone",
        catalognumber="NODATA 02",
        barcode="724385522925",
        isrc="GBAYE9700120",
        producer="Nigel Godrich",
        musicbrainz_albumid=RELEASE_ID,
        **OK_COMPUTER,
    )
    make_audio(root / "301.flac")
    tag_flac(
        root / "301.flac",
        title="Karma Police (Live)",
        tracknumber="6",
        musicbrainz_albumid=RELEASE_ID,
        **OK_COMPUTER,
    )
    return root


@pytest.mark.db
async def test_liner_notes_say_what_the_files_do(
    app: FastAPI, plex: FakePlex, liner_music: Path
) -> None:
    owner, sid = await owner_with_files(app, liner_music)
    notes = (await owner.get(f"/api/libraries/{sid}/library/albums/200/liner-notes")).json()
    assert (
        notes["release"]
        | {
            "label": "Parlophone",
            "catalog_number": "NODATA 02",
            "barcode": "724385522925",
            "date": "1997-05-21",
            "release_id": RELEASE_ID,
        }
        == notes["release"]
    )
    android, karma = notes["tracks"]
    assert android["item_key"] == 300
    assert android["credits"] == [
        {"role": "Written by", "names": ["Thom Yorke", "Jonny Greenwood"]},
        {"role": "Produced by", "names": ["Nigel Godrich"]},
    ]
    assert android["writers"] == ["Thom Yorke", "Jonny Greenwood"]
    assert android["isrc"] == "GBAYE9700120"
    assert android["file"]["format"] == "flac" and android["file"]["path"].endswith("300.flac")
    assert karma["credits"] == [] and karma["writers"] == []
    missing = await owner.get(f"/api/libraries/{sid}/library/albums/999/liner-notes")
    assert missing.status_code == 404


@pytest.mark.db
async def test_musicbrainz_credits_for_an_album(
    app: FastAPI,
    plex: FakePlex,
    liner_music: Path,
    mb: FakeMusicBrainz,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tests.test_files, "mb_release", credited_release)
    owner, sid = await owner_with_files(app, liner_music)
    found = (await owner.get(f"/api/libraries/{sid}/library/albums/200/credits")).json()
    assert found["release_id"] == RELEASE_ID
    assert [c["role"] for c in found["credits"]] == ["Produced by", "Mastered by"]
    android, karma = found["tracks"]
    assert android["item_key"] == 300
    assert android["credits"][0] == {
        "role": "Written by",
        "names": ["Thom Yorke", "Jonny Greenwood"],
    }
    assert android["played_by"][1] == {"role": "Guitar", "names": ["Jonny Greenwood", "Ed O'Brien"]}
    assert android["recorded_at"] == ["St Catherine's Court, Bath"]
    # Karma Police's file doesn't say which track it is: its number does.
    assert karma["item_key"] == 301 and karma["credits"][0]["role"] == "Produced by"


@pytest.mark.db
async def test_comparing_an_album_with_musicbrainz(
    app: FastAPI,
    plex: FakePlex,
    liner_music: Path,
    mb: FakeMusicBrainz,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tests.test_files, "mb_release", credited_release)
    owner, sid = await owner_with_files(app, liner_music)
    url = f"/api/libraries/{sid}/files/albums/200/musicbrainz/compare"
    # The likeliest: the release the files name.
    found = (await owner.post(url, json={}, headers=CSRF)).json()
    assert found["release"]["id"] == RELEASE_ID and found["source"] == "tags"
    files = {f["item_key"]: f for f in found["files"]}
    android, karma = files[300], files[301]
    assert android["track_id"].endswith("02") and karma["track_id"].endswith("06")
    # What the file already says; composers in any order and spacing.
    for field in ("title", "artist", "album", "tracknumber", "date", "composer", "label",
                  "catalognumber", "barcode", "isrc", "musicbrainz_albumid"):  # fmt: skip
        assert field in android["same"], field
    assert android["values"]["lyricist"] == "Thom Yorke"
    assert android["values"]["releasecountry"] == "GB"
    assert "genre" not in android["values"] and "genre" not in android["same"]
    # What differs, as it would be written.
    assert karma["values"]["title"] == "Karma Police"
    assert karma["values"]["label"] == "Parlophone"
    assert "composer" not in karma["values"]  # MusicBrainz names no writers for it
    assert "tracknumber" in karma["same"]

    # A release picked: compared with that one.
    picked = (await owner.post(url, json={"release_id": RELEASE_ID}, headers=CSRF)).json()
    assert picked["source"] is None and len(picked["files"]) == 2
    bad = await owner.post(url, json={"release_id": "not-one"}, headers=CSRF)
    assert bad.status_code == 422
