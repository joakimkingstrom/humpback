"""Humpback's own sonic analysis (humpback.sonic_file), as far as it's got: how much of
a library is analysed, what's known about a track, and the tracks that sound most like it."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, status
from fastapi import Path as InPath
from sqlalchemy import and_, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import (
    sonic_compare,
    sonic_file,
    sonic_hear,
    sonic_instruments,
    sonic_own,
    sonic_rounds,
    sonic_settings,
)
from humpback.api.deps import AdminDep, DbDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import (
    DialWordsIn,
    DialWordsOut,
    SonicAnalyserIn,
    SonicAnalyserOut,
    SonicCompareOut,
    SonicDialArtistOut,
    SonicDialSetOut,
    SonicFollowAnswerOut,
    SonicFollowGenreOut,
    SonicFollowPickIn,
    SonicFollowResultOut,
    SonicFollowRoundOut,
    SonicGenreOut,
    SonicHearAnswerIn,
    SonicHearAnswerOut,
    SonicHearResultOut,
    SonicHearRoundOut,
    SonicHeavierPickIn,
    SonicHeavierResultOut,
    SonicHeavierRoundOut,
    SonicInstrumentOut,
    SonicInstrumentTrackOut,
    SonicKindModelsOut,
    SonicModelIn,
    SonicModelOut,
    SonicOddPickOut,
    SonicOwnDialIn,
    SonicOwnDialNameOut,
    SonicOwnDialOut,
    SonicPairOut,
    SonicRoundTrackOut,
    SonicStatusOut,
    SonicTunerIn,
    SoundsLikeOut,
    TrackInstrumentOut,
    TrackSoundOut,
    TrackStyleOut,
)
from humpback.db.models import (
    Album,
    Artist,
    LibraryConnection,
    SonicFollowRound,
    SonicHearRound,
    SonicHeavierRound,
    SonicImport,
    SonicOwnDial,
    Track,
    TrackAnalysis,
    User,
)
from humpback.library.queries import visible

router = APIRouter(prefix="/api/libraries/{library_id}/sonic", tags=["sonic"])

# What's asked of the analyser: one for the instance (admins), whichever server it's read for.
analyser = APIRouter(prefix="/api/sonic/analyser", tags=["sonic"])

Kind = Literal["effnet_track", "effnet", "clap"]


async def _models_out(db: AsyncSession, data_dir: Path) -> list[SonicKindModelsOut]:
    found = await asyncio.to_thread(sonic_file.models, data_dir)
    chosen = await sonic_file.chosen_models(db)
    return [
        SonicKindModelsOut(
            kind=kind,
            going_by=found["models"].get(kind),
            chosen=chosen.get(kind),
            models=[
                SonicModelOut(model=model, tracks=tracks)
                for model, tracks in sorted(
                    (found["held"].get(kind) or {}).items(), key=lambda item: (-item[1], item[0])
                )
            ],
        )
        for kind in sonic_file.KINDS
    ]


@analyser.get("/models", response_model=list[SonicKindModelsOut])
async def sonic_models(db: DbDep, _: AdminDep, settings: SettingsDep) -> list[SonicKindModelsOut]:
    """The models each kind of numbers is held by (from this server's analyser, and from
    the open network), how many tracks each has, and which the app goes by."""
    return await _models_out(db, settings.data_dir)


@analyser.put("/models", response_model=list[SonicKindModelsOut])
async def choose_sonic_model(
    body: SonicModelIn, db: DbDep, _: AdminDep, settings: SettingsDep
) -> list[SonicKindModelsOut]:
    """Go by another model for a kind (None: the one most tracks have). Nothing is thrown
    away: the worker copies that model's numbers out, and places the tracks on the dials
    again. 404: no track has numbers by that model."""
    from humpback.worker import enqueue_sonic_file

    held = (await asyncio.to_thread(sonic_file.models, settings.data_dir))["held"]
    if body.model is not None and body.model not in (held.get(body.kind) or {}):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No track has numbers by that model")
    await sonic_file.choose_model(db, body.kind, body.model)
    await db.commit()
    await enqueue_sonic_file()
    return await _models_out(db, settings.data_dir)


async def _analyser_out(db: AsyncSession) -> SonicAnalyserOut:
    found = await sonic_settings.found(db)
    return SonicAnalyserOut(
        **await sonic_settings.chosen(db),
        looked_at=found.get("at"),
        levels=found.get("levels") or {},
        first=found.get("first") or 0,
        tracks=await sonic_settings.own_tracks(db),
        benchmark=found.get("benchmark"),
        problem=found.get("problem"),
    )


@analyser.get("", response_model=SonicAnalyserOut)
async def analyser_settings(db: DbDep, _: AdminDep) -> SonicAnalyserOut:
    """How much of each track the analyser hears, whether everything gets the quick level
    first, and how many tracks it does at once; with how many tracks are at each level."""
    return await _analyser_out(db)


@analyser.put("", response_model=SonicAnalyserOut)
async def choose_analyser_settings(
    body: SonicAnalyserIn, db: DbDep, _: AdminDep
) -> SonicAnalyserOut:
    """Choose them: the worker writes them beside the analyser's results, where it looks
    before each round."""
    from humpback.worker import enqueue_sonic_settings

    await sonic_settings.choose(db, **body.model_dump())
    await db.commit()
    await enqueue_sonic_settings()
    return await _analyser_out(db)


@router.get("", response_model=SonicStatusOut)
async def sonic_status(library_id: int, db: DbDep, user: UserDep) -> SonicStatusOut:
    conn = await get_connection(db, user, library_id)
    found = await db.get(SonicImport, conn.library_id)
    hidden = list(conn.server.tuner_hidden or [])
    words = _words_out(conn.server.dial_words)
    if found is None:
        return SonicStatusOut(available=False, tuner_hidden=hidden, dial_words=words)
    return SonicStatusOut(
        tuner_hidden=hidden,
        dial_words=words,
        available=found.problem is None,
        analysed=found.problem is None and found.matched > 0,
        imported_at=found.imported_at,
        tracks=found.tracks,
        matched=found.matched,
        in_file=found.in_file,
        unreadable=found.unreadable,
        problem=found.problem,
        dials=[d for d in sonic_rounds.DIALS if ((found.dials or {}).get(d) or {}).get("placed")],
        own_dials=[
            SonicOwnDialNameOut(
                slug=d.slug, low=d.low, high=d.high, preset=d.slug in sonic_own.PRESETS
            )
            for d in await sonic_own.dials(db, conn.library_id)
            if (d.state or {}).get("placed")
        ],
    )


@router.get("/tracks/{item_key}", response_model=TrackSoundOut)
async def track_sound(library_id: int, item_key: int, db: DbDep, user: UserDep) -> TrackSoundOut:
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn)
    found = await db.scalar(
        select(TrackAnalysis)
        .join(
            Track,
            and_(
                Track.library_id == TrackAnalysis.library_id,
                Track.item_key == TrackAnalysis.item_key,
            ),
        )
        .join(state, cond)
        .where(*where, Track.item_key == item_key)
    )
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not analysed")
    return TrackSoundOut(
        audio_id=found.audio_id,
        measures=found.measures,
        styles=[TrackStyleOut(style=style, score=score) for style, score in found.styles],
        heavy=found.heavy,
        energy=found.energy,
        curves={d: c for d, c in (found.curves or {}).items() if d in sonic_rounds.DIALS and c},
        instruments=[
            TrackInstrumentOut(name=name, share=share, along=along)
            for name, share, along in await sonic_instruments.in_track(
                db, conn.library_id, found.audio_id
            )
        ],
    )


@router.get("/tracks/{item_key}/sounds-like", response_model=list[SoundsLikeOut])
async def sounds_like(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    by: Kind = "effnet_track",
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
) -> list[SoundsLikeOut]:
    """The library's tracks that sound most like this one, by our own analysis, the nearest
    first; none when the track isn't analysed. `by` picks which of the analysis's sets of
    numbers to compare with."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn)
    if (
        await db.scalar(
            select(Track.item_key).join(state, cond).where(*where, Track.item_key == item_key)
        )
        is None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    # (Some may be out of this person's sight: more are asked for than shown.)
    near = await sonic_file.sounds_like(
        db, settings.data_dir, conn.library_id, item_key, by, limit * 2
    )
    scores = dict(near)
    rows = await db.execute(
        select(
            Track.item_key,
            Track.title,
            Track.original_title,
            Artist.title,
            Album.title,
            Album.thumb,
        )
        .join(state, cond)
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
        .outerjoin(
            Artist,
            and_(Artist.library_id == Track.library_id, Artist.item_key == Track.artist_item_key),
        )
        .where(*where, Track.item_key.in_(scores))
    )
    out = [
        SoundsLikeOut(
            item_key=key,
            title=title,
            artist=track_artist or artist,
            album=album,
            thumb=thumb,
            score=round(scores[key], 4),
        )
        for key, title, track_artist, artist, album, thumb in rows
    ]
    out.sort(key=lambda item: -item.score)
    return out[:limit]


@router.get("/compare", response_model=SonicCompareOut)
async def compare_with_plex(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    by: Kind = "effnet_track",
    depth: Annotated[int, Query(ge=1, le=40)] = 5,
    sample: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> SonicCompareOut:
    """How many of Plex's few nearest tracks are also ours (humpback.sonic_compare),
    overall and by genre, and how much every two of them agree: for the server's owner."""
    conn = await get_connection(db, user, library_id)
    if not conn.is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the server's owner")
    found = await sonic_compare.compare(
        db, settings.data_dir, conn.library_id, by, depth=depth, sample=sample
    )
    return SonicCompareOut(
        by=by,
        depth=depth,
        tracks=found.tracks,
        overlap=found.overlap,
        plex_same_artist=found.plex_same_artist,
        ours_same_artist=found.ours_same_artist,
        genres=[SonicGenreOut(genre=g, tracks=n, overlap=o) for g, n, o in found.genres],
        pairs=[SonicPairOut(one=a, other=b, overlap=o) for a, b, o in found.pairs],
    )


# --- the listening tests (humpback.sonic_rounds): for the server's owner ---------------


async def _owner(db: AsyncSession, user: User, library_id: int) -> LibraryConnection:
    conn = await get_connection(db, user, library_id)
    if not conn.is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the server's owner")
    return conn


async def _tracks(db: AsyncSession, library_id: int, keys: list[int]) -> list[SonicRoundTrackOut]:
    """These tracks, in the order asked for (one that's gone from the library is left out)."""
    rows = await db.execute(
        select(
            Track.item_key,
            Track.title,
            Track.original_title,
            Artist.title,
            Album.title,
            Track.duration_ms,
        )
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
        .outerjoin(
            Artist,
            and_(Artist.library_id == Track.library_id, Artist.item_key == Track.artist_item_key),
        )
        .where(Track.library_id == library_id, Track.item_key.in_(keys))
    )
    found = {
        key: SonicRoundTrackOut(
            item_key=key,
            title=title,
            artist=track_artist or artist,
            album=album,
            duration_ms=duration,
        )
        for key, title, track_artist, artist, album, duration in rows
    }
    return [found[key] for key in keys if key in found]


ROUNDS = rate_limit("sonic-rounds", limit=120, window=60)


@router.post("/follow/next", response_model=SonicFollowRoundOut | None, dependencies=[ROUNDS])
async def follow_next(
    library_id: int, db: DbDep, user: UserDep, settings: SettingsDep, by: Kind = "effnet_track"
) -> SonicFollowRoundOut | None:
    """A new "which follows better?" round (one left unanswered is dropped); nothing when no
    track has both Plex's nearest tracks and ours."""
    conn = await _owner(db, user, library_id)
    for _ in range(3):  # (a track of the round may have left the library since)
        found = await sonic_rounds.next_follow(db, settings.data_dir, user.id, conn.library_id, by)
        if found is None:
            return None
        picks = (
            [found.plex_key, found.ours_key]
            if found.plex_first
            else [found.ours_key, found.plex_key]
        )
        tracks = await _tracks(db, conn.library_id, [found.item_key, *picks])
        if len(tracks) == 3:
            return SonicFollowRoundOut(
                id=found.id, by=found.kind, track=tracks[0], first=tracks[1], second=tracks[2]
            )
    return None


@router.post("/follow/{round_id}", response_model=SonicFollowAnswerOut)
async def follow_answer(
    library_id: int, round_id: int, body: SonicFollowPickIn, db: DbDep, user: UserDep
) -> SonicFollowAnswerOut:
    """Answer a round, and learn which of the two was ours."""
    conn = await _owner(db, user, library_id)
    found = await db.get(SonicFollowRound, round_id)
    if found is None or (found.user_id, found.library_id) != (user.id, conn.library_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such round")
    if found.choice is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already answered")
    plex = "first" if found.plex_first else "second"
    if body.pick in ("both", "neither"):
        found.choice = body.pick
    else:
        found.choice = "plex" if body.pick == plex else "ours"
    found.plex_odd = plex in body.odd
    found.ours_odd = ("second" if found.plex_first else "first") in body.odd
    await db.commit()
    return SonicFollowAnswerOut(ours="second" if found.plex_first else "first")


@router.get("/follow", response_model=list[SonicFollowResultOut])
async def follow_results(library_id: int, db: DbDep, user: UserDep) -> list[SonicFollowResultOut]:
    """Your "which follows better?" answers so far, overall and by the first track's genre."""
    conn = await _owner(db, user, library_id)
    results = await sonic_rounds.follow_results(db, user.id, conn.library_id)
    keys = sorted({key for result in results for _, *both in result.odd for key in both})
    tracks = {t.item_key: t for t in await _tracks(db, conn.library_id, keys)}
    return [
        SonicFollowResultOut(
            by=result.kind,
            ours=result.overall.ours,
            plex=result.overall.plex,
            both=result.overall.both,
            neither=result.overall.neither,
            genres=[
                SonicFollowGenreOut(
                    genre=g, ours=t.ours, plex=t.plex, both=t.both, neither=t.neither
                )
                for g, t in result.genres
            ],
            ours_odd=result.ours_odd,
            plex_odd=result.plex_odd,
            odd=[
                SonicOddPickOut(whose=whose, track=tracks[first], pick=tracks[pick])
                for whose, first, pick in result.odd
                if first in tracks and pick in tracks
            ],
        )
        for result in results
    ]


@router.delete("/follow", status_code=status.HTTP_204_NO_CONTENT)
async def follow_start_over(library_id: int, db: DbDep, user: UserDep) -> None:
    """Throw away your "which follows better?" answers (say, ones given while trying it out
    before much was analysed)."""
    conn = await _owner(db, user, library_id)
    await db.execute(
        delete(SonicFollowRound).where(
            SonicFollowRound.user_id == user.id, SonicFollowRound.library_id == conn.library_id
        )
    )
    await db.commit()


async def _dial(db: AsyncSession, library_id: int, name: str) -> SonicOwnDial | None:
    """One of the server's own dials by its slug (none for the two everyone has). 404 when
    there's no such dial."""
    if name in sonic_rounds.DIALS:
        return None
    own = await sonic_own.find(db, library_id, name)
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such dial")
    return own


async def _own_out(db: AsyncSession, library_id: int, dials: list[SonicOwnDial]) -> list[Any]:
    keys = {int(k) for d in dials for k in [*d.low_artists, *d.high_artists]}
    names: dict[int, str] = {}
    if keys:
        rows = await db.execute(
            select(Artist.item_key, Artist.title).where(
                Artist.library_id == library_id, Artist.item_key.in_(keys)
            )
        )
        names = {key: title for key, title in rows}

    def artists(found: list[Any]) -> list[SonicDialArtistOut]:
        return [
            SonicDialArtistOut(item_key=int(k), title=names[int(k)])
            for k in found
            if int(k) in names
        ]

    return [
        SonicOwnDialOut(
            slug=d.slug,
            low=d.low,
            high=d.high,
            preset=d.slug in sonic_own.PRESETS,
            low_artists=artists(d.low_artists),
            high_artists=artists(d.high_artists),
            examples=len(d.low_examples) + len(d.high_examples),
            answers=int((d.state or {}).get("answers", 0)),
            placed=int((d.state or {}).get("placed", 0)),
            agreement=None
            if (d.state or {}).get("guess", True) or not (d.state or {}).get("set")
            else float((d.state or {}).get("agreement", 0.0)),
            guess=bool((d.state or {}).get("guess", bool(d.low_examples))),
        )
        for d in dials
    ]


@router.get("/dials", response_model=list[SonicOwnDialOut])
async def own_dials(library_id: int, db: DbDep, user: UserDep) -> list[Any]:
    """The server's own dials: the ones its owner made up, beside soft-to-heavy and
    calm-to-energetic."""
    conn = await _owner(db, user, library_id)
    return await _own_out(db, conn.library_id, await sonic_own.dials(db, conn.library_id))


@router.post("/dials", response_model=SonicOwnDialOut, status_code=status.HTTP_201_CREATED)
async def make_own_dial(library_id: int, body: SonicOwnDialIn, db: DbDep, user: UserDep) -> Any:
    """Make a dial: two ends with names, and optionally a few artists that stand for each
    end. With artists at both ends it has a first guess at once (see it with the dial's
    results); rounds then teach it. Its places are worked out within the hour."""
    conn = await _owner(db, user, library_id)
    low, high = body.low.strip(), body.high.strip()
    if not low or not high or low.lower() == high.lower():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The two ends need two names")
    try:
        made = await sonic_own.create(
            db, conn.library_id, user.id, low, high, body.low_artists, body.high_artists
        )
    except sonic_own.TooMany:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A server has at most {sonic_own.MOST} dials of its own"
        ) from None
    # (Its two names go to the analyser, for a first guess from the words.)
    from humpback.worker import enqueue_sonic_settings

    await enqueue_sonic_settings()
    return (await _own_out(db, conn.library_id, [made]))[0]


# The dials every library has (beside the server's own), as the DJ button knows them.
TUNER_DIALS = ("energy", "heavy", "popularity", "crowd", "rating")


@router.put("/tuner/{dial}", response_model=list[str])
async def show_on_tuner(
    library_id: int,
    dial: Annotated[str, InPath(max_length=16)],
    body: SonicTunerIn,
    db: DbDep,
    user: UserDep,
) -> list[str]:
    """Whether a dial shows on the DJ button, with a playing station's other dials (the
    owner's choice, for everyone). A dial left out still shows there while it's turned, so it
    can be turned back. Answers the dials left out."""
    conn = await _owner(db, user, library_id)
    if dial not in TUNER_DIALS:
        await _dial(db, conn.library_id, dial)
    library = conn.server
    others = [d for d in library.tuner_hidden or [] if d != dial]
    hidden = others if body.shown else [*others, dial]
    library.tuner_hidden = hidden
    await db.commit()
    return hidden


def _words_out(words: dict[str, dict[str, str]] | None) -> dict[str, DialWordsOut]:
    return {dial: DialWordsOut(**ends) for dial, ends in (words or {}).items()}


@router.put("/words/{dial}", response_model=dict[str, DialWordsOut])
async def name_dial_ends(
    library_id: int,
    dial: Annotated[str, InPath(max_length=16)],
    body: DialWordsIn,
    db: DbDep,
    user: UserDep,
) -> dict[str, DialWordsOut]:
    """The words at a dial's two ends, wherever it's turned (the owner's choice, for
    everyone): any of those every library has, or the server's own. An end left empty has
    the dial's own words again. Answers every dial's words that were changed."""
    conn = await _owner(db, user, library_id)
    if dial not in TUNER_DIALS:
        await _dial(db, conn.library_id, dial)
    library = conn.server
    ends = {end: word.strip() for end, word in body.model_dump().items() if word and word.strip()}
    others = {d: w for d, w in (library.dial_words or {}).items() if d != dial}
    library.dial_words = {**others, dial: ends} if ends else others
    await db.commit()
    return _words_out(library.dial_words)


@router.delete("/dials/{slug}", status_code=status.HTTP_204_NO_CONTENT)
async def drop_own_dial(library_id: int, slug: str, db: DbDep, user: UserDep) -> None:
    """Take a dial away, with everyone's answers for it and the tracks' places on it."""
    conn = await _owner(db, user, library_id)
    try:
        found = await sonic_own.remove(db, conn.library_id, slug)
    except sonic_own.Preset:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Every library has this dial: it can't be taken away"
        ) from None
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such dial")
    # (Nor is it left out of the DJ button's any more, nor are its ends named: there's no
    # dial for either.)
    if slug in (conn.server.tuner_hidden or []):
        conn.server.tuner_hidden = [d for d in conn.server.tuner_hidden if d != slug]
    if slug in (conn.server.dial_words or {}):
        conn.server.dial_words = {d: w for d, w in conn.server.dial_words.items() if d != slug}
    await db.commit()


@router.post("/heavier/next", response_model=SonicHeavierRoundOut | None, dependencies=[ROUNDS])
async def heavier_next(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    dial: str = "heavy",
) -> SonicHeavierRoundOut | None:
    """A new pair for a dial: "which is heavier?", or "which is more energetic?", or more of
    what one of the server's own dials is about (one left unanswered is dropped); nothing
    with fewer than two analysed tracks."""
    conn = await _owner(db, user, library_id)
    await _dial(db, conn.library_id, dial)
    for _ in range(3):
        found = await sonic_rounds.next_heavier(
            db, settings.data_dir, user.id, conn.library_id, dial=dial
        )
        if found is None:
            return None
        tracks = await _tracks(db, conn.library_id, [found.a_key, found.b_key])
        if len(tracks) == 2:
            return SonicHeavierRoundOut(id=found.id, a=tracks[0], b=tracks[1])
    return None


@router.post("/heavier/{round_id}", status_code=status.HTTP_204_NO_CONTENT)
async def heavier_answer(
    library_id: int, round_id: int, body: SonicHeavierPickIn, db: DbDep, user: UserDep
) -> None:
    conn = await _owner(db, user, library_id)
    found = await db.get(SonicHeavierRound, round_id)
    if found is None or (found.user_id, found.library_id) != (user.id, conn.library_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such round")
    if found.choice is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already answered")
    found.choice = body.pick
    await db.commit()


@router.delete("/heavier", status_code=status.HTTP_204_NO_CONTENT)
async def heavier_start_over(
    library_id: int, db: DbDep, user: UserDep, dial: str = "heavy"
) -> None:
    """Throw away your answers for a dial, and with them what it was taught."""
    conn = await _owner(db, user, library_id)
    await _dial(db, conn.library_id, dial)
    await db.execute(
        delete(SonicHeavierRound).where(
            SonicHeavierRound.user_id == user.id,
            SonicHeavierRound.library_id == conn.library_id,
            SonicHeavierRound.dial == dial,
        )
    )
    await db.commit()


@router.get("/heavier", response_model=SonicHeavierResultOut)
async def heavier_results(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    dial: str = "heavy",
) -> SonicHeavierResultOut:
    """A dial as your answers have taught it: how often it agrees with answers it wasn't
    taught with, the tracks it puts at each end, and whether the library's tracks have their
    places on it yet."""
    conn = await _owner(db, user, library_id)
    own = await _dial(db, conn.library_id, dial)
    result = await sonic_rounds.heavier_results(
        db, settings.data_dir, user.id, conn.library_id, dial
    )
    state = await db.get(SonicImport, conn.library_id)
    known = result.dial
    stood = own.state if own else ((state.dials if state else {}) or {}).get(dial, {})
    return SonicHeavierResultOut(
        dial=dial,
        guess=known.guess,
        guess_from=known.guess_from,
        placed=int((stood or {}).get("placed", 0)),
        answers=known.answers,
        decided=known.decided,
        needed=sonic_rounds.LEAST,
        sets=[SonicDialSetOut(name=name, agreement=agreement) for name, agreement in known.sets],
        best=known.best,
        heaviest=await _tracks(db, conn.library_id, result.heaviest),
        softest=await _tracks(db, conn.library_id, result.softest),
    )


# --- instruments -------------------------------------------------------------------------


@router.get("/instruments", response_model=list[SonicInstrumentOut])
async def instruments(library_id: int, db: DbDep, user: UserDep) -> list[SonicInstrumentOut]:
    """The instruments the analysis listens for, and how many tracks it hears each in (for
    anyone on the server: the instrument rule in playlists and instrument radios)."""
    conn = await get_connection(db, user, library_id)
    return [
        SonicInstrumentOut(name=name, tracks=tracks)
        for name, tracks in await sonic_instruments.instruments(db, conn.library_id)
    ]


@router.get("/instruments/{name}", response_model=list[SonicInstrumentTrackOut])
async def instrument_tracks(
    library_id: int,
    name: str,
    db: DbDep,
    user: UserDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
) -> list[SonicInstrumentTrackOut]:
    """The tracks the analysis hears the most of an instrument in, for checking by ear."""
    conn = await _owner(db, user, library_id)
    found = await sonic_instruments.tracks(db, conn.library_id, name, limit)
    known = {t.item_key: t for t in await _tracks(db, conn.library_id, [k for k, _, _ in found])}
    return [
        SonicInstrumentTrackOut(track=known[key], share=share, along=along)
        for key, share, along in found
        if key in known
    ]


# --- is it there? ------------------------------------------------------------------------


@router.post(
    "/instruments/{name}/rounds/next",
    response_model=SonicHearRoundOut | None,
    dependencies=[ROUNDS],
)
async def hear_next(
    library_id: int, name: str, db: DbDep, user: UserDep
) -> SonicHearRoundOut | None:
    """Ten seconds of a track to say whether the instrument is heard in (one left unanswered
    is dropped); nothing when there's nothing left to ask about."""
    conn = await _owner(db, user, library_id)
    for _ in range(3):
        found = await sonic_hear.next_round(db, user.id, conn.library_id, name)
        if found is None:
            return None
        tracks = await _tracks(db, conn.library_id, [found.item_key])
        if tracks:
            return SonicHearRoundOut(
                id=found.id,
                track=tracks[0],
                start_ms=found.at * sonic_hear.STRETCH_S * 1000,
                seconds=sonic_hear.STRETCH_S,
            )
    return None


@router.post("/instruments/{name}/rounds/{round_id}", response_model=SonicHearAnswerOut)
async def hear_answer(
    library_id: int, name: str, round_id: int, body: SonicHearAnswerIn, db: DbDep, user: UserDep
) -> SonicHearAnswerOut:
    """Whether you heard it there; the answer says what the analysis had made of it."""
    conn = await _owner(db, user, library_id)
    found = await db.get(SonicHearRound, round_id)
    if found is None or (found.user_id, found.library_id, found.name) != (
        user.id,
        conn.library_id,
        name,
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such round")
    if found.heard is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already answered")
    found.heard = body.heard
    said = found.guess >= await sonic_instruments.line(db, conn.library_id, name)
    await db.commit()
    return SonicHearAnswerOut(said=said)


@router.get("/instruments/{name}/rounds", response_model=SonicHearResultOut)
async def hear_results(library_id: int, name: str, db: DbDep, user: UserDep) -> SonicHearResultOut:
    """How often the analysis and you agree about an instrument, so far."""
    conn = await _owner(db, user, library_id)
    tally = await sonic_hear.results(db, user.id, conn.library_id, name)
    taught = (await sonic_instruments.lines(db, conn.library_id, name)).get(name)
    return SonicHearResultOut(
        said_yes=tally.said_yes,
        right_yes=tally.right_yes,
        said_no=tally.said_no,
        missed=tally.missed,
        answers=await sonic_instruments.answers(db, conn.library_id, name),
        needed=sonic_instruments.ENOUGH,
        taught=(
            None
            if taught is None
            else "stricter"
            if taught > sonic_instruments.SAYS_YES
            else "looser"
            if taught < sonic_instruments.SAYS_YES
            else "same"
        ),
    )


@router.delete("/instruments/{name}/rounds", status_code=status.HTTP_204_NO_CONTENT)
async def hear_start_over(library_id: int, name: str, db: DbDep, user: UserDep) -> None:
    """Throw away your answers for an instrument."""
    conn = await _owner(db, user, library_id)
    await db.execute(
        delete(SonicHearRound).where(
            SonicHearRound.user_id == user.id,
            SonicHearRound.library_id == conn.library_id,
            SonicHearRound.name == name,
        )
    )
    await db.commit()
