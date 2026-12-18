"""The info panel's Info tab: what an album's files say about it and its tracks, its sound
across its tracks, and the credits MusicBrainz has for its release."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession as Session

from humpback import musicbrainz
from humpback.api.deps import DbDep, HttpDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.base import router
from humpback.api.schemas import (
    CreditOut,
    LinerFileOut,
    LinerNotesOut,
    LinerReleaseOut,
    LinerSoundOut,
    LinerTrackOut,
    MbCreditsOut,
    MbTrackCreditsOut,
)
from humpback.db.models import LibraryConnection, MediaFile, Track, TrackAnalysis
from humpback.library.queries import visible
from humpback.liner_notes import Credit, release_credits, with_release
from humpback.tags.release_match import known_tags

# The credits a file's tags can hold: the tag editor's fields, then other tags by their key.
TAG_CREDITS = {
    "composer": "Written by",
    "lyricist": "Lyrics by",
    "arranger": "Arranged by",
    "conductor": "Conducted by",
}
OTHER_CREDITS = {
    "producer": "Produced by",
    "mixer": "Mixed by",
    "engineer": "Engineered by",
    "remixer": "Remixed by",
}
# What the analysis is sure enough of to say (as the About panel's sound).
KEY_SURE = 0.5
TEMPO_SURE = 0.2
STYLE_SURE = 0.15


def _names(values: Any) -> list[str]:
    """A tag's names: each value, and "A; B" split."""
    items = values if isinstance(values, list) else [values] if values else []
    out: list[str] = []
    for v in items:
        for name in re.split(r"\s*;\s*", str(v)):
            if name.strip() and name.strip() not in out:
                out.append(name.strip())
    return out


_known = known_tags


def _first(known: dict[str, list[str]], field: str) -> str | None:
    values = known.get(field) or []
    return str(values[0]).strip() or None if values else None


def _tag_credits(m: MediaFile) -> list[CreditOut]:
    known = _known(m)
    found: dict[str, list[str]] = {}
    for field, role in TAG_CREDITS.items():
        for name in _names(known.get(field)):
            if name not in found.setdefault(role, []):
                found[role].append(name)
    other = (m.all_tags or {}).get("other") or {}
    for key, values in other.items():
        bare = str(key).split(":", 1)[-1].lower()  # (ID3: TXXX:PRODUCER)
        if bare in OTHER_CREDITS:
            role = OTHER_CREDITS[bare]
            for name in _names(values):
                if name not in found.setdefault(role, []):
                    found[role].append(name)
    return [CreditOut(role=r, names=n) for r, n in found.items() if n]


def _file_out(m: MediaFile, owner: bool) -> LinerFileOut:
    audio = m.audio or {}
    return LinerFileOut(
        format=m.format,
        codec=audio.get("codec"),
        sample_rate=audio.get("sample_rate"),
        bits=audio.get("bits"),
        bitrate=audio.get("bitrate"),
        channels=audio.get("channels"),
        size=m.size,
        duration_ms=m.duration_ms,
        path=m.path if owner else None,
    )


async def _tracks(
    db: Session, user_id: int, conn: LibraryConnection, album_key: int
) -> list[Track]:
    state, cond, where = visible(Track, user_id, conn)
    found = list(
        await db.scalars(
            select(Track)
            .join(state, cond)
            .where(*where, Track.album_item_key == album_key)
            .order_by(Track.disc.nulls_last(), Track.number.nulls_last(), Track.title)
        )
    )
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    return found


async def _files(db: Session, library_id: int, keys: list[int]) -> dict[int, MediaFile]:
    """Each track's file (the first by path, where it has several)."""
    rows = await db.scalars(
        select(MediaFile)
        .where(
            MediaFile.library_id == library_id,
            MediaFile.item_key.in_(keys),
            MediaFile.error.is_(None),
        )
        .order_by(MediaFile.path)
    )
    out: dict[int, MediaFile] = {}
    for m in rows:
        if m.item_key is not None:
            out.setdefault(m.item_key, m)
    return out


async def _sound(db: Session, library_id: int, keys: list[int]) -> LinerSoundOut | None:
    rows = list(
        await db.scalars(
            select(TrackAnalysis).where(
                TrackAnalysis.library_id == library_id, TrackAnalysis.item_key.in_(keys)
            )
        )
    )
    if not rows:
        return None
    keys_heard: Counter[str] = Counter()
    tempos: list[float] = []
    styles: dict[str, float] = {}
    for a in rows:
        m = a.measures or {}
        if isinstance(m.get("key"), str) and float(m.get("key_strength") or 0) >= KEY_SURE:
            keys_heard[f"{m['key']} {m.get('mode') or ''}".strip()] += 1
        if isinstance(m.get("tempo_bpm"), int | float) and (
            float(m.get("tempo_strength") or 0) >= TEMPO_SURE
        ):
            tempos.append(float(m["tempo_bpm"]))
        for style, score in a.styles or []:
            styles[str(style)] = styles.get(str(style), 0.0) + float(score)
    shared = [
        s.split("---")[-1]
        for s, total in sorted(styles.items(), key=lambda x: -x[1])[:3]
        if total / len(rows) >= STYLE_SURE
    ]
    return LinerSoundOut(
        tracks=len(rows),
        keys=[k for k, _ in keys_heard.most_common(2)],
        tempo_low=round(min(tempos)) if tempos else None,
        tempo_high=round(max(tempos)) if tempos else None,
        styles=shared,
    )


@router.get("/library/albums/{item_key}/liner-notes", response_model=LinerNotesOut)
async def liner_notes(library_id: int, item_key: int, db: DbDep, user: UserDep) -> LinerNotesOut:
    """What the album's files say: each track's credits and file, the release's label,
    barcode and dates, and the album's sound across its analysed tracks."""
    conn = await get_connection(db, user, library_id)
    tracks = await _tracks(db, user.id, conn, item_key)
    keys = [t.item_key for t in tracks]
    files = await _files(db, conn.library_id, keys)
    knowns = [_known(m) for m in files.values()]

    def said(field: str) -> str | None:
        return next((v for k in knowns if (v := _first(k, field))), None)

    return LinerNotesOut(
        release=LinerReleaseOut(
            label=said("label"),
            catalog_number=said("catalognumber"),
            barcode=said("barcode"),
            date=said("date"),
            original_date=said("originaldate"),
            country=said("releasecountry"),
            media=said("media"),
            release_id=said("musicbrainz_albumid"),
        ),
        tracks=[
            LinerTrackOut(
                item_key=t.item_key,
                credits=_tag_credits(m) if (m := files.get(t.item_key)) else [],
                writers=_names(_known(m).get("composer")) if m else [],
                isrc=_first(_known(m), "isrc") if m else None,
                file=_file_out(m, conn.is_owner) if m else None,
            )
            for t in tracks
        ],
        sound=await _sound(db, conn.library_id, keys),
    )


def _credits_out(credits: list[Credit]) -> list[CreditOut]:
    return [CreditOut(role=c.role, names=c.names) for c in credits]


@router.get("/library/albums/{item_key}/credits", response_model=MbCreditsOut)
async def album_credits(
    library_id: int, item_key: int, db: DbDep, user: UserDep, http: HttpDep
) -> MbCreditsOut:
    """The credits MusicBrainz has for the album's release (the one its files' tags name):
    the release's own, and each track's (who wrote, produced, mixed and played it, and where
    it was recorded). Nothing when the files don't name a release."""
    conn = await get_connection(db, user, library_id)
    tracks = await _tracks(db, user.id, conn, item_key)
    files = await _files(db, conn.library_id, [t.item_key for t in tracks])
    named = Counter(
        str(v).lower()
        for m in files.values()
        if (v := (m.tags or {}).get("musicbrainz_albumid"))
        and musicbrainz.MBID.fullmatch(str(v).lower())
    )
    if not named:
        return MbCreditsOut(release_id=None, credits=[], recorded_at=[], tracks=[])
    release_id = named.most_common(1)[0][0]
    try:
        release, raw = await musicbrainz.release_with_credits(http, release_id)
    except musicbrainz.MusicBrainzError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    credits = release_credits(raw)
    by_id = {t.id: t for t in release.tracks}
    by_recording = {t.recording_id: t for t in reversed(release.tracks)}
    by_place = {(t.disc, t.position): t for t in release.tracks}
    out: list[MbTrackCreditsOut] = []
    for t in tracks:
        tags = (m.tags or {}) if (m := files.get(t.item_key)) else {}
        found = (
            by_id.get(str(tags.get("musicbrainz_releasetrackid") or "").lower())
            or by_recording.get(str(tags.get("musicbrainz_trackid") or "").lower())
            or by_place.get((t.disc or 1, t.number or 0))
        )
        if found is None:
            continue
        own = with_release(credits.of(found.id), credits)
        out.append(
            MbTrackCreditsOut(
                item_key=t.item_key,
                credits=_credits_out(own.credits),
                played_by=_credits_out(own.played_by),
                recorded_at=own.recorded_at,
                isrcs=own.isrcs,
            )
        )
    return MbCreditsOut(
        release_id=release.id,
        credits=_credits_out(credits.credits),
        recorded_at=credits.recorded_at,
        tracks=out,
    )
