"""Taking metadata in: what the claims this server holds change in its own library, by the
owner's rules (humpback.claims).

The library is what the files' tags say; every scan builds it from them again. What's taken
in lies on top, in the database only (nothing is written into the files), and is put back
after each scan by `apply`:

- **never**: the field is left as the tags have it;
- **fill blanks**: set only where the tags say nothing;
- **suggest**: offered on the review page; an accepted suggestion is applied from then on;
- **replace**: kept in step with the source.

A claim this server fetched itself goes by the rules for its own lookups, one a paired
server passed on by the rules for friends. This server's own answer is always the one used
where it has one.

Identity (an album's title and its tracks' titles) is never changed by a rule: the most one
does is offer the release's titles as one suggestion for the whole album.

Countries and band members aren't in the tags at all: they're kept in `artist_areas` and
`band_members`, where a friend's answer is put (or offered) when this server has none of
its own (`settle_lookups`).
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from typing import Any, cast

from sqlalchemy import Table, and_, bindparam, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import claims, cover_songs, my_library, own_library
from humpback.claims import (
    ALBUM_FIELDS,
    COUNTRY,
    COVER,
    FILL,
    FRIENDS,
    IDENTITY,
    MEMBERS,
    NETWORK,
    NEVER,
    ORIGINAL_ARTISTS,
    OWN,
    RELEASE,
    REPLACE,
    SUGGEST,
)
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    AgreedClaim,
    Album,
    Artist,
    ArtistArea,
    BandMembers,
    BroughtReleaseType,
    Claim,
    ItemTag,
    Library,
    MediaFile,
    MetadataSuggestion,
    SongCover,
    Tag,
    Track,
)
from humpback.sync.parse import core_title, normalise_title

APPLIED_KEY = "metadata.applied"
CHUNK = 5000
OPEN, ACCEPTED, REFUSED = "open", "accepted", "refused"
# What an album is when nothing says what kind of release it is (the tags never do).
NO_KIND = "Album"
_DATE = re.compile(r"^(\d{4})(?:-(\d{2})-(\d{2}))?")
# Typographic quotes, dashes and the ellipsis, as their plain forms.
_MARKS = {0x2019: "'", 0x2018: "'", 0x201C: '"', 0x201D: '"', 0x2010: "-", 0x2013: "-",
          0x2014: "-", 0x2026: "..."}  # fmt: skip


# What kind of change a suggestion is: it adds where there's nothing, it adds detail to what's
# there (the day to a year, genres beside the ones there), or it changes what's there.
ADDS, MORE, CHANGES = "adds", "more", "changes"


def kind_of_change(name: str, was: dict[str, Any], value: dict[str, Any]) -> str:
    """How much a suggestion asks: the ones that only add can be accepted without a look."""
    if name == "genres":
        had = {str(g).casefold() for g in was.get("genres") or []}
        new = {str(g).casefold() for g in value.get("genres") or []}
        return ADDS if not had else MORE if had <= new else CHANGES
    if name == "dates":
        old = str(was.get("date") or "")
        if not old:
            return ADDS
        return MORE if len(old) == 4 and str(value.get("date") or "").startswith(old) else CHANGES
    if name == "labels":
        return CHANGES if was.get("label") else ADDS
    if name == "release_types":
        return ADDS if (was.get("type") or NO_KIND) == NO_KIND else CHANGES
    if name in ("countries", "band_members"):
        return ADDS
    if name == ORIGINAL_ARTISTS:
        return CHANGES if was.get("artist") else ADDS
    return CHANGES  # titles


def _plain(text: Any) -> str:
    """A title for comparing: typographic quotes and dashes, case and spacing don't make
    two titles different."""
    text = unicodedata.normalize("NFKC", str(text or "")).translate(_MARKS)
    return " ".join(text.casefold().split())


def _date(text: Any) -> tuple[int, dt.date | None] | None:
    """A year, and the full date when there is one."""
    found = _DATE.match(str(text or ""))
    if not found or not 1000 <= int(found.group(1)) <= 2999:
        return None
    try:
        full = dt.date.fromisoformat(found.group(0)) if found.group(2) else None
    except ValueError:
        full = None
    return int(found.group(1)), full


def _genre(name: str, known: dict[str, str]) -> str:
    """A genre as the library already writes it ("Trip Hop"), else with capitals."""
    return known.get(name.casefold()) or " ".join(w[:1].upper() + w[1:] for w in name.split())


def _offered(name: str, value: dict[str, Any], known: dict[str, str]) -> dict[str, Any] | None:
    """What a release claim has for a field (None: nothing)."""
    if name == "genres":
        genres = sorted({_genre(str(g), known) for g in value.get("genres") or [] if str(g)})
        return {"genres": genres} if genres else None
    if name == "dates":
        date = _date(value.get("first_released"))
        return {"date": (date[1].isoformat() if date[1] else str(date[0]))} if date else None
    if name == "labels":
        return {"label": str(value["label"])[:255]} if value.get("label") else None
    return {"type": str(value["type"])[:40]} if value.get("type") else None


class _Now:
    """An album as it is: what its fields hold, and what they'll hold."""

    def __init__(self, row: Any, genres: list[str], brought: str | None = None) -> None:
        self.key: int = row.item_key
        self.title: str = row.title
        self.year: int | None = row.year
        self.released: dt.date | None = row.released
        self.label: str | None = row.studio
        # Never in the tags: from a claim, or failing that what Plex had it down as
        # (brought over). That counts as blank still, so a lookup's answer takes its place.
        self.brought = brought
        self.kind = brought or NO_KIND
        self.genres = sorted(genres)
        self.was = (row.title, row.year, row.released, row.studio, row.release_type)
        self.had_genres = list(self.genres)

    def value(self, name: str) -> dict[str, Any]:
        if name == "genres":
            return {"genres": self.genres}
        if name == "dates":
            date = self.released.isoformat() if self.released else None
            return {"date": date or (str(self.year) if self.year else None)}
        if name == "labels":
            return {"label": self.label}
        return {"type": self.kind}

    def blank(self, name: str) -> bool:
        if name == "release_types":
            return self.kind in (NO_KIND, self.brought)
        return not next(iter(self.value(name).values()))

    def differs(self, name: str, offered: dict[str, Any]) -> bool:
        if name == "genres":
            return {g.casefold() for g in self.genres} != {g.casefold() for g in offered["genres"]}
        if name == "dates":
            new = _date(offered["date"])
            assert new is not None
            if self.year != new[0]:
                return True
            return new[1] is not None and self.released != new[1]
        return _plain(next(iter(self.value(name).values()))) != _plain(next(iter(offered.values())))

    def put(self, name: str, offered: dict[str, Any]) -> None:
        if name == "genres":
            self.genres = sorted(str(g) for g in offered["genres"])
        elif name == "dates":
            if (new := _date(offered["date"])) is not None:
                self.year, self.released = new
        elif name == "labels":
            self.label = str(offered["label"])
        else:
            self.kind = str(offered["type"])

    @property
    def changed(self) -> bool:
        return self.was != (self.title, self.year, self.released, self.label, self.kind)


def _titles(
    album: _Now, tracks: list[Any], value: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Where the release's titles differ from the album's: what's offered and what's there
    now (None: nothing differs). Track titles only when the album has the release's tracks,
    all of them, so a title is never put on the wrong track."""
    new: dict[str, Any] = {"title": None, "tracks": []}
    old: dict[str, Any] = {"title": None, "tracks": []}
    if value.get("title") and _plain(value["title"]) != _plain(album.title):
        new["title"], old["title"] = str(value["title"]), album.title
    theirs = {(int(d), int(n)): str(t) for d, n, t in value.get("tracks") or []}
    ours = {(t.disc or 1, t.number or 0): t.title for t in tracks}
    if theirs and len(ours) == len(tracks) and set(ours) == set(theirs):
        for place in sorted(ours):
            if theirs[place] and _plain(theirs[place]) != _plain(ours[place]):
                new["tracks"].append([*place, theirs[place]])
                old["tracks"].append([*place, ours[place]])
    return (new, old) if new["title"] or new["tracks"] else None


async def _suggest(
    db: AsyncSession,
    had: dict[tuple[int, str], MetadataSuggestion],
    seen: set[tuple[int, str]],
    library_id: int,
    kind: str,
    key: int,
    name: str,
    value: dict[str, Any],
    was: dict[str, Any],
    peer_id: int | None,
) -> None:
    """Offer a change (once: one that was refused isn't offered again, unless what's offered
    has changed)."""
    seen.add((key, name))
    row = had.get((key, name))
    network = peer_id is not None and peer_id < 0
    peer_id = None if network else peer_id
    if row is None:
        row = MetadataSuggestion(
            library_id=library_id, item_key=key, kind=kind, field=name,
            value=value, was=was, peer_id=peer_id, network=network, state=OPEN,
            change=kind_of_change(name, was, value),
        )  # fmt: skip
        db.add(row)
        had[(key, name)] = row
    elif row.state == OPEN or row.value != value:
        row.value, row.was, row.peer_id, row.state = value, was, peer_id, OPEN
        row.network = network
        row.change = kind_of_change(name, was, value)
        row.decided_at = None


async def _tidy(
    db: AsyncSession, had: dict[tuple[int, str], MetadataSuggestion], seen: set[tuple[int, str]]
) -> None:
    """Open suggestions nothing stands behind any more are gone."""
    for place, row in had.items():
        if row.state == OPEN and place not in seen:
            await db.delete(row)


async def _suggestions(
    db: AsyncSession, library_id: int, kind: str
) -> dict[tuple[int, str], MetadataSuggestion]:
    rows = await db.scalars(
        select(MetadataSuggestion).where(
            MetadataSuggestion.library_id == library_id, MetadataSuggestion.kind == kind
        )
    )
    return {(row.item_key, row.field): row for row in rows}


# In place of a paired server's id: what the open network agrees on, and (ONLY_AGREED)
# what it agrees on but hasn't had long or widely enough to be put in unasked.
THE_NETWORK = -1
ONLY_AGREED = -2


def _source(peer_id: int | None) -> str:
    """Whose rules an answer goes by, from where it came."""
    if peer_id is None:
        return OWN
    return NETWORK if peer_id < 0 else FRIENDS


async def _release_claims(
    db: AsyncSession, mbids: list[str], peers: list[int], network: bool = False
) -> dict[str, tuple[dict[str, Any], int | None]]:
    """Each release's claim: this server's own, else a trusted server's (the first paired),
    else (with `network`) what servers of the open network agree on."""
    out: dict[str, tuple[dict[str, Any], int | None]] = {}
    whose: Any = Claim.peer_id.is_(None)
    if peers:
        whose = whose | Claim.peer_id.in_(peers)
    for start in range(0, len(mbids), CHUNK):
        keys = [f"{RELEASE}/{mbid}" for mbid in mbids[start : start + CHUNK]]
        rows = await db.execute(
            select(Claim.key, Claim.value, Claim.peer_id)
            .where(Claim.key.in_(keys), whose, Claim.spot.is_distinct_from("mismatch"))
            .order_by(Claim.peer_id.is_not(None), Claim.peer_id)
        )
        for key, value, peer_id in rows:
            out.setdefault(key.split("/", 1)[1], (value, peer_id))
        if network:
            agreed = await db.execute(
                select(AgreedClaim.key, AgreedClaim.value, AgreedClaim.level).where(
                    AgreedClaim.key.in_(keys)
                )
            )
            for key, value, level in agreed:
                whose = THE_NETWORK if level == "established" else ONLY_AGREED
                out.setdefault(key.split("/", 1)[1], (value, whose))
    return out


async def apply(db: AsyncSession, server: Library) -> dict[str, int]:
    """Put what's taken in on top of the library the tags describe. Returns, by field, how
    many albums have something taken in. Run after each scan; safe to run at any time."""
    sid = server.id
    rules = await claims.rules(db)
    peers = await claims.trusted(db)
    mine = (Album.library_id == sid, Album.section_key == own_library.SECTION)
    rows = (
        await db.execute(
            select(
                Album.item_key, Album.mbid, Album.title, Album.year, Album.released,
                Album.studio, Album.release_type,
            ).where(*mine, Album.mbid.is_not(None))
        )
    ).all()  # fmt: skip
    found = await _release_claims(
        db,
        sorted({row.mbid for row in rows}),
        peers,
        rules.any(NETWORK, ALBUM_FIELDS, FILL, SUGGEST),
    )
    genres: dict[int, list[str]] = {}
    known: dict[str, str] = {}
    for key, name in await db.execute(
        select(ItemTag.item_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .join(
            Album,
            (Album.library_id == ItemTag.library_id) & (Album.item_key == ItemTag.item_key),
        )
        .where(ItemTag.library_id == sid, Tag.kind == "genre", *mine)
    ):
        genres.setdefault(key, []).append(name)
        known.setdefault(name.casefold(), name)
    had = await _suggestions(db, sid, "album")
    seen: set[tuple[int, str]] = set()
    with_titles = {
        row.item_key
        for row in rows
        if row.mbid in found
        and (
            rules.of(_source(found[row.mbid][1]), IDENTITY) != NEVER
            or (row.item_key, IDENTITY) in had
        )
    }
    tracks: dict[int, list[Any]] = {}
    wanted = sorted(with_titles)
    for start in range(0, len(wanted), CHUNK):
        for t in await db.execute(
            select(Track.album_item_key, Track.item_key, Track.disc, Track.number, Track.title)
            .where(
                Track.library_id == sid,
                Track.album_item_key.in_(wanted[start : start + CHUNK]),
            )
        ):  # fmt: skip
            tracks.setdefault(t.album_item_key, []).append(t)

    kinds = dict(
        (
            await db.execute(
                select(BroughtReleaseType.item_key, BroughtReleaseType.release_type).where(
                    BroughtReleaseType.library_id == sid
                )
            )
        ).all()
    )
    counts = dict.fromkeys((*ALBUM_FIELDS, IDENTITY), 0)
    changed: list[_Now] = []
    regenre: dict[int, set[str]] = {}
    retitle: list[dict[str, Any]] = []
    for row in rows:
        album = _Now(row, genres.get(row.item_key, []), kinds.get(row.item_key))
        value, peer_id = found.get(row.mbid, ({"missing": True}, None))
        source = _source(peer_id)
        if not value.get("missing"):
            for name in ALBUM_FIELDS:
                offered = _offered(name, value, known)
                decided = had.get((album.key, name))
                if decided is not None and decided.state == ACCEPTED:
                    album.put(name, decided.value)
                    counts[name] += 1
                    continue
                if offered is None:
                    continue
                rule = rules.of(source, name)
                if rule == FILL and peer_id == ONLY_AGREED:
                    rule = SUGGEST  # (put in unasked only once it's established)
                if rule == REPLACE or (rule == FILL and album.blank(name)):
                    album.put(name, offered)
                    counts[name] += 1
                elif rule == SUGGEST and album.differs(name, offered):
                    await _suggest(
                        db, had, seen, sid, "album", album.key, name, offered,
                        album.value(name), peer_id,
                    )  # fmt: skip
        decided = had.get((album.key, IDENTITY))
        if decided is not None and decided.state == ACCEPTED:
            counts[IDENTITY] += 1
            if decided.value.get("title"):
                album.title = str(decided.value["title"])
            new = {(int(d), int(n)): str(t) for d, n, t in decided.value.get("tracks") or []}
            for t in tracks.get(album.key, []):
                title = new.get((t.disc or 1, t.number or 0))
                if title and title != t.title:
                    retitle.append(
                        {"key": t.item_key, "title": title, "norm": normalise_title(title),
                         "core": core_title(title)}
                    )  # fmt: skip
        elif not value.get("missing") and rules.of(source, IDENTITY) != NEVER:
            if differ := _titles(album, tracks.get(album.key, []), value):
                await _suggest(
                    db, had, seen, sid, "album", album.key, IDENTITY, differ[0], differ[1], peer_id
                )
        if album.changed:
            changed.append(album)
        if album.genres != album.had_genres:
            regenre[album.key] = set(album.genres)
    await _tidy(db, had, seen)

    if changed:
        albums = cast(Table, Album.__table__)
        await db.execute(
            albums.update()
            .where(albums.c.library_id == sid, albums.c.item_key == bindparam("key"))
            .values(
                title=bindparam("new_title"), title_norm=bindparam("norm"), year=bindparam("y"),
                released=bindparam("date"), studio=bindparam("label"),
                release_type=bindparam("kind"),
            ),
            [
                {"key": a.key, "new_title": a.title, "norm": normalise_title(a.title),
                 "y": a.year, "date": a.released, "label": a.label, "kind": a.kind}
                for a in changed
            ],
        )  # fmt: skip
    # A kind is only ever taken in: an album without a release ID is an album, or what
    # Plex had it down as.
    brought = select(BroughtReleaseType.item_key).where(BroughtReleaseType.library_id == sid)
    await db.execute(
        update(Album)
        .where(
            *mine,
            Album.mbid.is_(None),
            Album.release_type != NO_KIND,
            Album.item_key.not_in(brought),
        )
        .values(release_type=NO_KIND)
        .execution_options(synchronize_session=None)
    )
    await db.execute(
        update(Album)
        .where(
            *mine,
            Album.mbid.is_(None),
            BroughtReleaseType.library_id == sid,
            BroughtReleaseType.item_key == Album.item_key,
            Album.release_type != BroughtReleaseType.release_type,
        )
        .values(release_type=BroughtReleaseType.release_type)
        .execution_options(synchronize_session=None)
    )
    if regenre:
        await own_library._genres(db, sid, regenre)
    if retitle:
        titles = cast(Table, Track.__table__)
        await db.execute(
            titles.update()
            .where(titles.c.library_id == sid, titles.c.item_key == bindparam("key"))
            .values(
                title=bindparam("new_title"), title_norm=bindparam("norm"),
                title_core=bindparam("core"),
            ),
            [{"key": t["key"], "new_title": t["title"], "norm": t["norm"], "core": t["core"]}
             for t in retitle],
        )  # fmt: skip
    await db.commit()
    return counts


# --- countries and band members: lookups, not tags ---------------------------------------


async def _put_country(
    db: AsyncSession, mbid: str, value: dict[str, Any], when: dt.datetime, peer_id: int
) -> None:
    code = value.get("code")
    await db.execute(
        insert(ArtistArea)
        .values(key=f"mbid:{mbid}", country_code=code, checked_at=when, peer_id=peer_id)
        .on_conflict_do_nothing()
    )


async def _put_members(
    db: AsyncSession, mbid: str, value: dict[str, Any], when: dt.datetime, peer_id: int
) -> None:
    await db.execute(
        insert(BandMembers)
        .values(
            mbid=mbid, is_group=bool(value.get("group")), members=value.get("members") or [],
            checked_at=when, error=None, peer_id=peer_id,
        )
        .on_conflict_do_nothing()
    )  # fmt: skip


_LOOKUPS = ((COUNTRY, "countries"), (MEMBERS, "band_members"))


async def settle_lookups(db: AsyncSession, server: Library) -> dict[str, int]:
    """Friends' answers about artists, by the rules: put where this server's own would be
    (when it has none), offered for review, or not used at all. Returns how many of each
    are in use."""
    sid = server.id
    rules = await claims.rules(db)
    peers = await claims.trusted(db)
    had = await _suggestions(db, sid, "artist")
    seen: set[tuple[int, str]] = set()
    artists: dict[str, int] = {}
    for key, mbid in await db.execute(
        select(Artist.item_key, Artist.mbid).where(
            Artist.library_id == sid,
            Artist.section_key == own_library.SECTION,
            Artist.mbid.is_not(None),
        )
    ):
        if mbid:
            artists.setdefault(mbid, key)
    counts: dict[str, int] = {}
    for kind, name in _LOOKUPS:
        put = _put_country if kind == COUNTRY else _put_members
        rule = rules.of(FRIENDS, name)
        model: Any = ArtistArea if kind == COUNTRY else BandMembers
        # What a friend's answer was put in for before, and isn't by the rules as they are
        # now, is taken out again (an accepted suggestion is put back below).
        gone = model.peer_id.is_not(None)
        if rule == FILL and peers:
            gone = gone & model.peer_id.not_in(peers)
        await db.execute(delete(model).where(gone))
        rows = (
            (
                await db.execute(
                    select(Claim.key, Claim.value, Claim.fetched_at, Claim.peer_id)
                    .where(
                        Claim.key.like(f"{kind}/%"),
                        Claim.peer_id.in_(peers),
                        Claim.spot.is_distinct_from("mismatch"),
                    )
                    .order_by(Claim.peer_id)
                )
            ).all()
            if peers
            else []
        )
        used = 0
        for key, value, when, peer_id in rows:
            mbid = key.split("/", 1)[1]
            artist = artists.get(mbid)
            decided = had.get((artist, name)) if artist is not None else None
            if rule == FILL or (decided is not None and decided.state == ACCEPTED):
                await put(db, mbid, value, when, peer_id)
                used += 1
            elif (
                rule == SUGGEST
                and artist is not None
                and (value.get("code") or value.get("members"))
            ):
                held = await db.get(model, f"mbid:{mbid}" if kind == COUNTRY else mbid)
                if held is None or (kind == COUNTRY and held.country_code is None):
                    shown = {"code": value.get("code")} if kind == COUNTRY else value
                    blank = {"code": None} if kind == COUNTRY else {"group": False, "members": []}
                    await _suggest(
                        db, had, seen, sid, "artist", artist, name, shown, blank, peer_id
                    )
        counts[name] = used
    await _tidy(db, had, seen)
    await db.commit()
    return counts


# --- whose song a cover is: the file's tag, and Cover songs' lookups ----------------------


async def apply_covers(db: AsyncSession, library_id: int) -> int:
    """Whose song each cover is, as it's shown (`tracks.cover_of`): the file's "original
    artist" tag and what Cover songs found, by the rules. A cover marked by hand is the
    owner's own word, and an accepted suggestion stays. Where this server has no answer of
    its own, a paired server's is used by the rule for friends: its claim about the same
    recording (by MusicBrainz ID), naming the original artist by ID. Returns how many tracks
    have a lookup's answer in place of what their tag says. Safe to run at any time."""
    rules = await claims.rules(db)
    rule, friends_rule = rules.of(OWN, ORIGINAL_ARTISTS), rules.of(FRIENDS, ORIGINAL_ARTISTS)
    theirs = await _friends_covers(db, library_id) if friends_rule != NEVER else {}
    had = await _suggestions(db, library_id, "track")
    seen: set[tuple[int, str]] = set()
    accepted = [key for (key, _), row in had.items() if row.state == ACCEPTED]
    found = and_(
        SongCover.artist_key == Track.artist_key,
        SongCover.title_norm == Track.title_norm,
        SongCover.status == "cover",
        SongCover.original_artist.is_not(None),
    )
    rows = await db.execute(
        select(
            Track.item_key, Track.cover_of_tag, Track.cover_of,
            SongCover.original_artist, SongCover.source, SongCover.original_artist_mbid,
            Track.cover_of_tag_mbid, Track.cover_of_mbid,
        )
        .outerjoin(SongCover, found)
        .where(
            Track.library_id == library_id,
            or_(
                SongCover.artist_key.is_not(None),
                Track.cover_of.is_distinct_from(Track.cover_of_tag),
                Track.cover_of_mbid.is_distinct_from(Track.cover_of_tag_mbid),
                Track.item_key.in_(accepted or [0]),
                Track.item_key.in_(_chunked(theirs)),
            ),
        )
    )  # fmt: skip
    used = 0
    changed: list[dict[str, Any]] = []

    async def offer(key: int, tag: str | None, value: dict[str, Any], peer: int | None) -> None:
        # (The artist's ID, found out later, doesn't offer again what was refused.)
        decided = had.get((key, ORIGINAL_ARTISTS))
        if decided is not None and decided.value.get("artist") == value["artist"]:
            value = decided.value if decided.state != OPEN else value
        await _suggest(
            db, had, seen, library_id, "track", key, ORIGINAL_ARTISTS, value, {"artist": tag}, peer
        )

    for key, tag, now, lookup, source, mbid, tag_mbid, now_mbid in rows.all():
        decided = had.get((key, ORIGINAL_ARTISTS))
        friend = None if lookup else theirs.get(key)
        # The name shown, and the same artist's MusicBrainz ID where whoever named them
        # knows it (the file's own ID is its own name's).
        new, new_mbid = tag, tag_mbid
        if lookup and source == cover_songs.MANUAL:
            new, new_mbid = lookup, mbid
        elif decided is not None and decided.state == ACCEPTED:
            if accepted_name := str(decided.value.get("artist") or ""):
                new, new_mbid = accepted_name, decided.value.get("mbid")
        elif lookup and (rule == REPLACE or (rule == FILL and not tag)):
            new, new_mbid = lookup, mbid
        elif lookup and rule == SUGGEST and _plain(lookup) != _plain(tag):
            await offer(key, tag, {"artist": lookup} | ({"mbid": mbid} if mbid else {}), None)
        elif friend and (friends_rule == REPLACE or (friends_rule == FILL and not tag)):
            new, new_mbid = friend[0], friend[1]
        elif friend and friends_rule == SUGGEST and _plain(friend[0]) != _plain(tag):
            await offer(key, tag, {"artist": friend[0], "mbid": friend[1]}, friend[2])
        if new and _plain(new) != _plain(tag):
            used += 1
        if new and not new_mbid and _plain(new) == _plain(tag):
            new_mbid = tag_mbid  # (the same artist as the file names)
        if not new_mbid and lookup and mbid and _plain(new) == _plain(lookup):
            new_mbid = mbid  # (the tag's name, which a lookup knows the ID of)
        if new != now or new_mbid != now_mbid:
            changed.append({"key": key, "new": new, "new_id": new_mbid if new else None})
    await _tidy(db, had, seen)
    if changed:
        tracks = cast(Table, Track.__table__)
        await db.execute(
            tracks.update()
            .where(tracks.c.library_id == library_id, tracks.c.item_key == bindparam("key"))
            .values(cover_of=bindparam("new"), cover_of_mbid=bindparam("new_id")),
            changed,
        )
    await db.commit()
    return used


def _chunked(keys: dict[int, Any]) -> list[int]:
    """Keys for an IN: never none (which would be an empty list), nor more than fit."""
    return list(keys)[:30_000] or [0]


async def _friends_covers(db: AsyncSession, library_id: int) -> dict[int, tuple[str, str, int]]:
    """What paired servers whose metadata is in use say about the library's recordings that
    are covers: the original artist's name and MusicBrainz ID, and the server, by track. The
    recording's ID is the file's tag first, then the library's."""
    peers = await claims.trusted(db)
    if not peers:
        return {}
    recording = func.coalesce(MediaFile.tags["musicbrainz_trackid"].astext, Track.mbid)
    rows = await db.execute(
        select(Track.item_key, Claim.value, Claim.peer_id)
        .outerjoin(
            MediaFile,
            (MediaFile.library_id == Track.library_id) & (MediaFile.item_key == Track.item_key),
        )
        .join(Claim, Claim.key == func.concat(f"{COVER}/", recording))
        .where(
            Track.library_id == library_id,
            Claim.peer_id.in_(peers),
            # (This server's own answer that it's the artist's own song stands.)
            ~select(SongCover.status)
            .where(
                SongCover.artist_key == Track.artist_key,
                SongCover.title_norm == Track.title_norm,
                SongCover.status == "original",
            )
            .exists(),
        )
        .order_by(Track.item_key, Claim.peer_id)
    )
    out: dict[int, tuple[str, str, int]] = {}
    for key, value, peer_id in rows:
        if value.get("cover") and value.get("artist") and value.get("name"):
            out.setdefault(key, (str(value["name"]), str(value["artist"]), int(peer_id)))
    return out


async def covers_everywhere(db: AsyncSession) -> None:
    """`apply_covers` for every library (after Cover songs looked more up, or a cover was
    marked by hand), with the settings page's count kept in step."""
    own = await own_library.find(db)
    for library_id in list(await db.scalars(select(Library.id))):
        used = await apply_covers(db, library_id)
        if own is not None and library_id == own.id:
            kept = dict(await get_instance_value(db, APPLIED_KEY) or {})
            if kept:
                kept["counts"] = dict(kept.get("counts") or {}) | {ORIGINAL_ARTISTS: used}
                await put_instance_value(db, APPLIED_KEY, kept)
                await db.commit()


async def settle(db: AsyncSession, server: Library) -> dict[str, int]:
    """What's taken in, put on the library as it is (after a scan has built it, or when a
    suggestion was accepted). The counts are kept for the settings page."""
    counts = await apply(db, server) | await settle_lookups(db, server)
    counts[ORIGINAL_ARTISTS] = await apply_covers(db, server.id)
    # (New artists may belong in someone's own part of the library, or gone ones leave it.)
    await my_library.refresh_all(db, server.id)
    await put_instance_value(
        db, APPLIED_KEY, {"counts": counts, "at": dt.datetime.now(dt.UTC).isoformat()}
    )
    await db.commit()
    return counts


async def retake(db: AsyncSession, server: Library) -> dict[str, int]:
    """Everything again, from the tags up: the library as the files have it, then what's
    taken in by the rules as they are now (after a rule changed, new answers came, or a
    paired server's metadata was taken out)."""
    await own_library.build(db, server)
    return await settle(db, server)
