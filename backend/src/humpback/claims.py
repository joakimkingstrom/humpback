"""Claims: what a source answered, kept with where it came from, and the rules for what
this server does with them.

A claim is one answer, not a row of the library: "MusicBrainz says this about release X",
with the address asked, when, and a hash of the answer. This server's own lookups are claims
(`peer_id` None); so is what a paired server looked up and passed on
(humpback.federation.metadata). What a claim is about is its key:

- ``release/<mbid>``: the release's kind, first release date, label, genres, title and track
  titles (one MusicBrainz request an album);
- ``country/<mbid>``: where an artist is from (kept in `artist_areas`, as before);
- ``members/<mbid>``: a band's members (kept in `band_members`, as before);
- ``cover/<mbid>``: whether a recording is a cover, of which song (MusicBrainz's "work"), and
  who has recorded that song as their own. Whose song it is goes by MusicBrainz ID, not by
  name: MusicBrainz doesn't say which recording came first, so the artist is named only
  when another source did (humpback.cover_songs), as one of those who recorded it.

What happens to a claim is the owner's choice, field by field and by where it came from (this
server's own lookups, or a friend's server): never, fill blanks, suggest or replace
(humpback.take_in applies them). Identity (titles) is never changed by itself: the most any
rule does is suggest, an album at a time.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz, own_library
from humpback.band_members import GROUP_TYPES, members_of
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import AgreedClaim, Album, Claim, PeerMetadata

log = logging.getLogger(__name__)

SOURCE = "musicbrainz"
RELEASE, COUNTRY, MEMBERS, COVER = "release", "country", "members", "cover"
KINDS = (RELEASE, COUNTRY, MEMBERS, COVER)
KEY = re.compile(r"^(release|country|members|cover)/([0-9a-f-]{36})$")

NEVER, FILL, SUGGEST, REPLACE = "never", "fill", "suggest", "replace"
# What comes from the files' tags, and can be added to or kept in step.
ALBUM_FIELDS = ("genres", "dates", "labels", "release_types")
# A track's, from its file's tag too: whose song a cover is (the lookups are Cover songs').
ORIGINAL_ARTISTS = "original_artists"
TRACK_FIELDS = (ORIGINAL_ARTISTS,)
# What only ever comes from a lookup: there's no tag to fill in or replace.
LOOKUP_FIELDS = ("countries", "band_members")
IDENTITY = "identity"
FIELDS = (*ALBUM_FIELDS, *TRACK_FIELDS, *LOOKUP_FIELDS, IDENTITY)
# Where an answer comes from: this server's own lookups, a paired server, or what several
# servers of the open network with standing agree on (humpback.federation.standing).
OWN, FRIENDS, NETWORK = "own", "friends", "network"
SOURCES = (OWN, FRIENDS, NETWORK)
RULES_KEY = "metadata.rules"

BATCH = 300  # albums a run (about ten minutes)
PAUSE = 1.0  # seconds, on top of MusicBrainz's own one-a-second spacing
MOST_GENRES = 6
MOST_TRACKS = 2000
MOST_BY = 25  # artists with their own recordings of a song, the ones with most first


def allowed(source: str, name: str) -> tuple[str, ...]:
    """The rules a field can have from a source. The open network's word is only ever for
    what an album's tags hold, and never replaces what's there."""
    if source == NETWORK:
        return (NEVER, SUGGEST, FILL) if name in ALBUM_FIELDS else (NEVER,)
    if name == IDENTITY:
        return (NEVER, SUGGEST)
    if name in LOOKUP_FIELDS:
        return (NEVER, FILL) if source == OWN else (NEVER, SUGGEST, FILL)
    return (NEVER, FILL, SUGGEST, REPLACE)


def _fits(source: str, name: str, rule: str) -> str:
    """A rule as the field can have it: identity is at most suggested (even by "replace"),
    and a lookup has nothing to replace."""
    can = allowed(source, name)
    if rule in can:
        return rule
    if source == NETWORK:
        return FILL if rule == REPLACE and FILL in can else NEVER
    if name == IDENTITY:
        return SUGGEST if rule == REPLACE else NEVER
    return FILL  # a lookup field: replace, or this server's own "suggest"


def cautious(rule: str) -> str:
    """One step more careful: what a friend's server gets where this server's own lookups
    have `rule`."""
    return {REPLACE: FILL, FILL: SUGGEST}.get(rule, rule)


def _start(tags: str, identity: str) -> dict[str, dict[str, str]]:
    own = (
        dict.fromkeys(ALBUM_FIELDS, tags)
        | dict.fromkeys(TRACK_FIELDS, tags)
        | dict.fromkeys(LOOKUP_FIELDS, FILL)
    )
    friends = {name: cautious(rule) for name, rule in own.items()}
    # A friend's word on identity is one step behind this server's own, too.
    # The open network's is offered, never put in, until the owner says otherwise.
    network = dict.fromkeys(FIELDS, NEVER) | dict.fromkeys(ALBUM_FIELDS, SUGGEST)
    return {
        OWN: own | {IDENTITY: identity},
        FRIENDS: friends | {IDENTITY: NEVER if tags != REPLACE else identity},
        NETWORK: network,
    }


# The starting points: "Add to my tags, don't change them" (the default), "Leave my tags
# alone" (suggestions only) and "Keep everything up to date".
STARTS = {
    "add": _start(FILL, NEVER),
    "leave": _start(SUGGEST, SUGGEST),
    "keep": _start(REPLACE, SUGGEST),
}
DEFAULT = "add"


@dataclass(frozen=True)
class Rules:
    own: dict[str, str] = field(default_factory=lambda: dict(STARTS[DEFAULT][OWN]))
    friends: dict[str, str] = field(default_factory=lambda: dict(STARTS[DEFAULT][FRIENDS]))
    network: dict[str, str] = field(default_factory=lambda: dict(STARTS[DEFAULT][NETWORK]))

    def of(self, source: str, name: str) -> str:
        return {OWN: self.own, FRIENDS: self.friends, NETWORK: self.network}[source][name]

    def any(self, source: str, names: tuple[str, ...], *rules: str) -> bool:
        return any(self.of(source, name) in rules for name in names)

    @property
    def start(self) -> str:
        """The starting point these are, or "custom"."""
        mine = {OWN: self.own, FRIENDS: self.friends, NETWORK: self.network}
        return next((name for name, rules in STARTS.items() if rules == mine), "custom")


def _read(kept: Any, source: str) -> dict[str, str]:
    given = kept.get(source) if isinstance(kept, dict) else None
    given = given if isinstance(given, dict) else {}
    # Rules kept before a field was there: the field is as the starting point they are has
    # it ("Keep everything up to date" stays that, with the new field kept up to date too).
    for start in STARTS.values():
        if given and all(start[source].get(name) == rule for name, rule in given.items()):
            given = start[source]
            break
    return {
        name: _fits(source, name, str(given.get(name, default)))
        if given.get(name, default) in (NEVER, FILL, SUGGEST, REPLACE)
        else default
        for name, default in STARTS[DEFAULT][source].items()
    }


async def rules(db: AsyncSession) -> Rules:
    kept = await get_instance_value(db, RULES_KEY)
    return Rules(_read(kept, OWN), _read(kept, FRIENDS), _read(kept, NETWORK))


async def set_rules(
    db: AsyncSession,
    own: dict[str, str],
    friends: dict[str, str],
    network: dict[str, str] | None = None,
) -> Rules:
    if network is None:
        network = (await rules(db)).network
    new = Rules(
        _read({OWN: own}, OWN),
        _read({FRIENDS: friends}, FRIENDS),
        _read({NETWORK: network}, NETWORK),
    )
    await put_instance_value(
        db, RULES_KEY, {OWN: new.own, FRIENDS: new.friends, NETWORK: new.network}
    )
    return new


# --- what MusicBrainz says ----------------------------------------------------------------


def release_kind(group: dict[str, Any]) -> str | None:
    """One kind for a release group, in the words Plex uses too: what sets it apart first
    (Live, Compilation, Soundtrack…), else Album, EP or Single."""
    secondary = [str(s) for s in group.get("secondary-types") or []]
    for first in ("Live", "Compilation"):
        if first in secondary:
            return first
    if secondary:
        return secondary[0][:40]
    primary = group.get("primary-type")
    return str(primary)[:40] if primary else None


def _genre_names(*holders: dict[str, Any]) -> list[str]:
    """Genres by how many people gave them, the release group's before the release's."""
    out: list[str] = []
    for holder in holders:
        genres = sorted(
            (g for g in holder.get("genres") or [] if isinstance(g, dict) and g.get("name")),
            key=lambda g: (-int(g.get("count") or 0), str(g["name"])),
        )
        for g in genres:
            if (name := str(g["name"]).strip()[:80]) and name not in out:
                out.append(name)
    return out[:MOST_GENRES]


def release_value(raw: dict[str, Any]) -> dict[str, Any]:
    """What a release claim holds, from MusicBrainz's answer."""
    group = raw.get("release-group") or {}
    labels = [
        str((info.get("label") or {}).get("name") or "")
        for info in raw.get("label-info") or []
        if isinstance(info, dict)
    ]
    tracks: list[list[Any]] = []
    media = [m for m in raw.get("media") or [] if m.get("tracks")]
    for disc, medium in enumerate(media, start=1):
        for t in medium.get("tracks") or []:
            title = t.get("title") or (t.get("recording") or {}).get("title") or ""
            tracks.append(
                [int(medium.get("position") or disc), int(t.get("position") or 0), str(title)[:500]]
            )
    return {
        "title": str(raw.get("title") or "")[:500],
        "artist": musicbrainz.credit(raw.get("artist-credit"))[:500],
        "type": release_kind(group),
        "first_released": str(group.get("first-release-date") or "")[:10] or None,
        "label": next((name[:255] for name in labels if name), None),
        "genres": _genre_names(group, raw),
        "tracks": tracks[:MOST_TRACKS],
    }


def members_value(raw: dict[str, Any]) -> dict[str, Any]:
    """What a members claim holds: MusicBrainz's part of a band's members (their Wikipedia
    summaries and photos are each server's own to fetch)."""
    if raw.get("type") not in GROUP_TYPES:
        return {"group": False, "members": []}
    return {"group": True, "members": members_of(raw)}


NOT_KNOWN: dict[str, Any] = {
    "cover": None, "work": None, "title": None, "artist": None, "name": None, "by": [],
}  # fmt: skip


def cover_work(recording: dict[str, Any]) -> tuple[bool | None, dict[str, Any] | None]:
    """Whether MusicBrainz has the recording as a cover (None: it doesn't link it to a
    song), and the song it's a recording of."""
    performances = [
        r
        for r in recording.get("relations") or []
        if r.get("type") == "performance" and isinstance(r.get("work"), dict)
    ]
    if not performances:
        return None, None
    cover = next((r for r in performances if "cover" in (r.get("attributes") or [])), None)
    if cover is None:
        return False, performances[0]["work"]
    return True, cover["work"]


def cover_value(recording: dict[str, Any], work: dict[str, Any] | None) -> dict[str, Any]:
    """What a cover claim holds, from MusicBrainz's answers: the recording's link to its song
    and, for a cover, the song's recordings that aren't covers (`by`: whose they are, by
    MusicBrainz ID, with how many each has). The artist is left open: see `named`."""
    cover, song = cover_work(recording)
    if cover is None or song is None:
        return dict(NOT_KNOWN)
    found = musicbrainz.MBID.fullmatch(str(song.get("id") or ""))
    out = dict(NOT_KNOWN) | {
        "cover": cover,
        "work": str(song.get("id")) if found else None,
        "title": str(song.get("title") or "")[:500] or None,
    }
    if not cover or work is None:
        return out
    counts: dict[str, int] = {}
    names: dict[str, str] = {}
    for relation in work.get("relations") or []:
        theirs = relation.get("recording")
        if relation.get("type") != "performance" or not isinstance(theirs, dict):
            continue
        if "cover" in (relation.get("attributes") or []):
            continue
        credit = theirs.get("artist-credit") or []
        artist = credit[0].get("artist") if credit and isinstance(credit[0], dict) else None
        mbid = str((artist or {}).get("id") or "")
        if not musicbrainz.MBID.fullmatch(mbid):
            continue
        counts[mbid] = counts.get(mbid, 0) + 1
        names.setdefault(mbid, str((artist or {}).get("name") or "")[:200])
    first = sorted(counts, key=lambda mbid: (-counts[mbid], mbid))[:MOST_BY]
    out["by"] = [{"mbid": m, "name": names[m], "count": counts[m]} for m in first]
    return out


def named(value: dict[str, Any], mbid: str | None = None, name: str | None = None) -> str | None:
    """One of those who recorded a cover's song as their own (`by`), by MusicBrainz ID or by
    name as `plain` reads it; None when it's none of them."""
    for one in value.get("by") or []:
        if mbid and one.get("mbid") == mbid:
            return str(one["mbid"])
        if name and _plain(one.get("name")) == _plain(name):
            return str(one["mbid"])
    return None


def _plain(text: Any) -> str:
    return " ".join(str(text or "").casefold().split())


def asked(key: str) -> str:
    """The address a claim's source is asked at."""
    kind, mbid = key.split("/", 1)
    if kind == COVER:
        return f"{musicbrainz.URL}/recording/{mbid}?inc=work-rels"
    if kind == RELEASE:
        return f"{musicbrainz.URL}/release/{mbid}?inc={musicbrainz.RELEASE_DETAILS}"
    if kind == MEMBERS:
        return f"{musicbrainz.URL}/artist/{mbid}?inc=artist-rels"
    return f"{musicbrainz.URL}/artist/{mbid}"


def _hash(raw: Any) -> str:
    return hashlib.sha256(
        json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def fetch(http: httpx.AsyncClient, key: str) -> tuple[dict[str, Any], str | None]:
    """A claim's value straight from MusicBrainz, and its answer's hash (None: MusicBrainz
    has no such thing, which is an answer too). Raises MusicBrainzError when it's busy or
    can't be reached."""
    found = KEY.match(key)
    if found is None:
        raise ValueError("not a claim's key")
    kind, mbid = found.groups()
    if kind == COVER:
        try:
            recording = await musicbrainz.lookup(http, "recording", mbid, "work-rels", cache=False)
        except musicbrainz.NotFound:
            return dict(NOT_KNOWN), None
        cover, song = cover_work(recording)
        work = None
        if cover and song is not None:
            try:
                work = await musicbrainz.lookup(
                    http, "work", str(song.get("id")), "recording-rels+artist-credits", cache=False
                )
            except musicbrainz.NotFound:
                work = None
        return cover_value(recording, work), _hash([recording, work])
    try:
        if kind == RELEASE:
            raw = await musicbrainz.release_details(http, mbid)
            return release_value(raw), _hash(raw)
        raw = await musicbrainz.lookup(
            http, "artist", mbid, "artist-rels" if kind == MEMBERS else None, cache=False
        )
    except musicbrainz.NotFound:
        if kind == RELEASE:
            return {"missing": True}, None
        return ({"code": None} if kind == COUNTRY else {"group": False, "members": []}), None
    if kind == COUNTRY:
        return {"code": musicbrainz.artist_country_of(raw)}, _hash(raw)
    return members_value(raw), _hash(raw)


async def keep(
    db: AsyncSession, key: str, value: dict[str, Any], raw_hash: str | None, when: dt.datetime
) -> None:
    """Keep what this server fetched itself (replacing what it fetched before)."""
    stmt = insert(Claim).values(
        key=key, value=value, source=SOURCE, asked=asked(key), fetched_at=when, raw_hash=raw_hash
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["key"],
            index_where=Claim.peer_id.is_(None),
            set_={
                "value": stmt.excluded.value,
                "asked": stmt.excluded.asked,
                "fetched_at": stmt.excluded.fetched_at,
                "raw_hash": stmt.excluded.raw_hash,
            },
        )
    )


async def trusted(db: AsyncSession) -> list[int]:
    """The paired servers whose metadata is in use: those it's turned on for. One that was
    stopped is still among them: what it gave stays until an admin decides about it."""
    return list(await db.scalars(select(PeerMetadata.peer_id).where(PeerMetadata.take.is_(True))))


async def taking(db: AsyncSession) -> list[int]:
    """The paired servers more is taken from: turned on, and not stopped."""
    return list(
        await db.scalars(
            select(PeerMetadata.peer_id).where(
                PeerMetadata.take.is_(True), PeerMetadata.stopped_at.is_(None)
            )
        )
    )


async def to_look_up(db: AsyncSession, limit: int = BATCH) -> list[str]:
    """The library's releases this server should ask MusicBrainz about: those with a
    MusicBrainz ID it holds no answer for. A friend's answer counts when friends' answers are
    used as they are (not only suggested): that's asking a friend before the source."""
    own = await own_library.find(db)
    now = await rules(db)
    names = (*ALBUM_FIELDS, IDENTITY)
    if own is None or not now.any(OWN, names, FILL, SUGGEST, REPLACE):
        return []
    held = select(Claim.id).where(Claim.key == func.concat(f"{RELEASE}/", Album.mbid))
    if now.any(FRIENDS, ALBUM_FIELDS, FILL, REPLACE) and (peers := await trusted(db)):
        held = held.where(Claim.peer_id.is_(None) | Claim.peer_id.in_(peers))
    else:
        held = held.where(Claim.peer_id.is_(None))
    # So too what the open network agrees on, when that's put in as it is.
    agreed = select(AgreedClaim.key).where(
        AgreedClaim.key == func.concat(f"{RELEASE}/", Album.mbid),
        AgreedClaim.level == "established",
        literal(now.any(NETWORK, ALBUM_FIELDS, FILL)),
    )
    found = await db.scalars(
        select(Album.mbid)
        .where(
            Album.library_id == own.id,
            Album.section_key == own_library.SECTION,
            Album.mbid.is_not(None),
            ~held.exists(),
            ~agreed.exists(),
        )
        .group_by(Album.mbid)
        .order_by(Album.mbid)
        .limit(limit)
    )
    return [mbid for mbid in found if mbid and musicbrainz.MBID.fullmatch(mbid)]


async def look_up(db: AsyncSession, http: httpx.AsyncClient, limit: int = BATCH) -> int:
    """Ask MusicBrainz about the library's releases; returns how many were asked about.
    Stops early when MusicBrainz is unreachable or busy (tried next run)."""
    done = 0
    for mbid in await to_look_up(db, limit):
        if done:
            await asyncio.sleep(PAUSE)
        key = f"{RELEASE}/{mbid}"
        try:
            value, raw_hash = await fetch(http, key)
        except musicbrainz.MusicBrainzError as exc:
            log.info("MusicBrainz release lookups paused: %s", exc)
            break
        await keep(db, key, value, raw_hash, dt.datetime.now(dt.UTC))
        await db.commit()
        done += 1
    return done
