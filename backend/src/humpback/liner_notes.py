"""What a release's liner notes would say, from MusicBrainz: who wrote each track (its work's
composers and lyricists), who produced, mixed and engineered it, who played what, and where it
was recorded. Read from one release lookup with every relationship in
(musicbrainz.release_with_credits), for the info panel's Info tab, and for the composers,
lyricists and ISRCs its Tags tab suggests.

Credits of the release itself (a producer of the whole album) are kept apart from each
track's own: a track shows its own, and the release's for what it has none of."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Relationship types, by what the credit says. Writing comes from the recording's work.
WRITING = {
    "composer": "Written by",
    "writer": "Written by",
    "lyricist": "Lyrics by",
    "librettist": "Libretto by",
}
CREDITS = {
    "producer": "Produced by",
    "arranger": "Arranged by",
    "orchestrator": "Arranged by",
    "instrument arranger": "Arranged by",
    "vocal arranger": "Arranged by",
    "conductor": "Conducted by",
    "chorus master": "Chorus master",
    "mix": "Mixed by",
    "recording": "Recorded by",
    "engineer": "Engineered by",
    "audio": "Engineered by",
    "sound": "Engineered by",
    "mastering": "Mastered by",
    "remixer": "Remixed by",
}
# The order the roles are listed in.
ORDER = [
    "Written by", "Lyrics by", "Libretto by", "Produced by", "Executive producer",
    "Arranged by", "Conducted by", "Chorus master", "Mixed by", "Recorded by",
    "Engineered by", "Mastered by", "Remixed by",
]  # fmt: skip
# Words on a relationship that say how, not what (an additional guitar is a guitar).
HOW = {
    "additional", "guest", "solo", "minor", "co", "assistant", "associate", "executive",
    "live", "task", "translated", "transliterated", "instrumental", "bowed", "plucked",
}  # fmt: skip


@dataclass
class Credit:
    role: str
    names: list[str]


@dataclass
class TrackCredits:
    credits: list[Credit] = field(default_factory=list)
    played_by: list[Credit] = field(default_factory=list)
    recorded_at: list[str] = field(default_factory=list)
    isrcs: list[str] = field(default_factory=list)

    def names(self, role: str) -> list[str]:
        return next((c.names for c in self.credits if c.role == role), [])


@dataclass
class ReleaseCredits:
    credits: list[Credit]
    recorded_at: list[str]
    tracks: dict[str, TrackCredits]  # by the release track's id

    def of(self, track_id: str | None) -> TrackCredits:
        return self.tracks.get(track_id or "", TrackCredits())


def _name(rel: dict[str, Any]) -> str | None:
    artist = rel.get("artist") or {}
    name = rel.get("target-credit") or artist.get("name")
    return str(name).strip() if name else None


def _add(found: dict[str, list[str]], role: str, name: str) -> None:
    names = found.setdefault(role, [])
    if name not in names:
        names.append(name)


def _ordered(found: dict[str, list[str]]) -> list[Credit]:
    rank = {r: i for i, r in enumerate(ORDER)}
    return [Credit(r, n) for r, n in sorted(found.items(), key=lambda x: rank.get(x[0], 99))]


def _what(rel: dict[str, Any]) -> list[str]:
    """What a performer did: the instruments, or the kind of vocals."""
    kinds = [a for a in rel.get("attributes") or [] if a not in HOW]
    kind = rel.get("type")
    if kind == "vocal":
        return [a if "vocal" in a else f"{a} vocals" for a in kinds] or ["vocals"]
    if kind == "instrument":
        return kinds or ["instruments"]
    if kind == "programming":
        return ["programming"]
    if kind == "performing orchestra":
        return ["orchestra"]
    return kinds or ["performer"]


def _credits(
    rels: list[dict[str, Any]], found: dict[str, list[str]], players: dict[str, list[str]]
) -> list[str]:
    """Artist and place relationships: credits into `found`, performers into `players` (by
    name, what they did), and the places it was recorded at (returned)."""
    places: list[str] = []
    for rel in rels:
        kind = rel.get("type") or ""
        if rel.get("target-type") == "place":
            place = rel.get("place") or {}
            if kind in ("recorded at", "recorded in") and place.get("name"):
                area = (place.get("area") or {}).get("name")
                where = (
                    f"{place['name']}, {area}"
                    if area and area not in place["name"]
                    else place["name"]
                )
                if where not in places:
                    places.append(where)
            continue
        if rel.get("target-type") != "artist":
            continue
        name = _name(rel)
        if not name:
            continue
        if kind in ("instrument", "vocal", "performer", "performing orchestra", "programming"):
            did = players.setdefault(name, [])
            did.extend(w for w in _what(rel) if w not in did)
        elif kind == "producer" and "executive" in (rel.get("attributes") or []):
            _add(found, "Executive producer", name)
        elif kind in CREDITS:
            _add(found, CREDITS[kind], name)
    return places


def _played_by(players: dict[str, list[str]]) -> list[Credit]:
    """Who played what: "Guitar, banjo: Idris Vale", those who played the same together."""
    out: list[Credit] = []
    for name, did in players.items():
        role = ", ".join(did)
        role = role[:1].upper() + role[1:]
        same = next((c for c in out if c.role == role), None)
        if same:
            same.names.append(name)
        else:
            out.append(Credit(role, [name]))
    return out


def track_credits(recording: dict[str, Any]) -> TrackCredits:
    """A recording's own credits, its work's writers among them."""
    found: dict[str, list[str]] = {}
    players: dict[str, list[str]] = {}
    rels = recording.get("relations") or []
    for rel in rels:
        if rel.get("target-type") != "work" or rel.get("type") != "performance":
            continue
        for wrel in (rel.get("work") or {}).get("relations") or []:
            name = _name(wrel)
            if wrel.get("target-type") == "artist" and wrel.get("type") in WRITING and name:
                _add(found, WRITING[wrel["type"]], name)
    places = _credits(rels, found, players)
    isrcs = [str(i) for i in recording.get("isrcs") or [] if i]
    return TrackCredits(_ordered(found), _played_by(players), places, isrcs)


def release_credits(raw: dict[str, Any]) -> ReleaseCredits:
    """Every credit of a release (musicbrainz.release_with_credits's answer)."""
    found: dict[str, list[str]] = {}
    players: dict[str, list[str]] = {}
    places = _credits(raw.get("relations") or [], found, players)
    tracks = {
        t["id"]: track_credits(t.get("recording") or {})
        for m in raw.get("media") or []
        for t in m.get("tracks") or []
        if t.get("id")
    }
    credits = _ordered(found)
    if players:
        credits += _played_by(players)
    return ReleaseCredits(credits, places, tracks)


def with_release(track: TrackCredits, release: ReleaseCredits) -> TrackCredits:
    """A track's credits, and the release's for the roles the track has none of."""
    roles = {c.role for c in track.credits}
    credits = track.credits + [
        c for c in release.credits if c.role not in roles and c.role in ORDER
    ]
    rank = {r: i for i, r in enumerate(ORDER)}
    credits.sort(key=lambda c: rank.get(c.role, 99))
    return TrackCredits(
        credits, track.played_by, track.recorded_at or release.recorded_at, track.isrcs
    )
