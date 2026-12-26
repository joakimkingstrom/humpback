"""An artist's genres, from what their music's tagged with and what the analyser hears in it.

The tags know most: they come from people who know the artist, on the artist and on each of
their albums. The analyser fills in for music with few tags or none, and settles what the tags
leave open. By itself it isn't enough: anything quiet and spacious sounds like Ambient to it,
so post-rock, and singers with a guitar, came out as Electronic.

A tag says how much it speaks for each genre ("Pop Rock" for two, "Rock" for one but not very
strongly, as nearly everything's tagged with it). Every album counts the same however many
tags it has, and so do the artist's own tags, as one more album.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import Any, Literal, cast

Genre = Literal[
    "rock",
    "metal",
    "pop",
    "electronic",
    "hiphop",
    "funk",
    "jazz",
    "classical",
    "folk",
    "blues",
    "reggae",
    "soundtracks",
    "other",
]

# How much the tags count next to what's heard, once an artist has this many albums' worth of
# them (the more the tags say, the less is left to hearing).
TAGS_COUNT = 6.0
TAGS_ENOUGH = 0.5
# A second genre: at least this much of the main one's share, and of it all.
SECOND = 0.6
SECOND_LEAST = 0.22
MOST_GENRES = 3

# Tags said of nearly anything, or of two genres at once, and how much they say of each. Those
# with nothing say nothing of the genre. (Names as `_plain` leaves them.)
_SAYS: dict[str, dict[str, float]] = {
    "rock": {"rock": 0.4},
    "pop": {"pop": 0.7},
    "electronic": {"electronic": 0.5},
    "metal": {"metal": 0.8},
    "alternative/indie rock": {"rock": 0.3},
    "alternative pop/rock": {"rock": 0.3},
    "contemporary pop/rock": {"rock": 0.15, "pop": 0.15},
    "adult alternative pop/rock": {"rock": 0.15, "pop": 0.15},
    "pop/rock": {"rock": 0.15, "pop": 0.15},
    "adult contemporary": {"pop": 0.4},
    "adult alternative": {},
    "album rock": {"rock": 0.6},
    "alternative rock": {"rock": 0.7},
    "college rock": {"rock": 0.5},
    "pop rock": {"rock": 0.6, "pop": 0.4},
    "soft rock": {"rock": 0.5, "pop": 0.4},
    "yacht rock": {"rock": 0.5, "pop": 0.4},
    "piano rock": {"rock": 0.5, "pop": 0.4},
    "electronic rock": {"rock": 0.6, "electronic": 0.4},
    "electronicore": {"metal": 0.6, "electronic": 0.3},
    "dance rock": {"rock": 0.5, "electronic": 0.3},
    "dance punk": {"rock": 0.7, "electronic": 0.3},
    "new wave": {"rock": 0.5, "pop": 0.4},
    "synth pop": {"pop": 0.6, "electronic": 0.6},
    "electropop": {"pop": 0.8, "electronic": 0.4},
    "indietronica": {"electronic": 0.5, "rock": 0.3, "pop": 0.2},
    "indie electronic": {"electronic": 0.5, "rock": 0.3, "pop": 0.2},
    "dance pop": {"pop": 1.0, "electronic": 0.2},
    "alternative dance": {"electronic": 0.6, "rock": 0.3},
    "club/dance": {"electronic": 0.4, "pop": 0.2},
    "club": {"electronic": 0.4},
    "dance": {"electronic": 0.3, "pop": 0.3},
    "dream pop": {"rock": 0.6, "pop": 0.4},
    "ambient pop": {"pop": 0.4, "electronic": 0.4, "rock": 0.2},
    "indie pop": {"pop": 0.7, "rock": 0.4},
    "power pop": {"rock": 0.8, "pop": 0.2},
    "noise pop": {"rock": 0.8},
    "jangle pop": {"rock": 0.7, "pop": 0.3},
    "chamber pop": {"pop": 0.5, "rock": 0.4},
    "baroque pop": {"pop": 0.6, "rock": 0.4},
    "psychedelic pop": {"rock": 0.6, "pop": 0.4},
    "progressive pop": {"rock": 0.6, "pop": 0.4},
    "britpop": {"rock": 1.0},
    "post britpop": {"rock": 1.0},
    "emo pop": {"rock": 0.8},
    "pop metal": {"rock": 0.5, "metal": 0.5},
    "ballad": {"pop": 0.4},
    "easy listening": {"pop": 0.5, "jazz": 0.3},
    "lounge": {"jazz": 0.4, "pop": 0.3},
    "standards": {"jazz": 0.7, "pop": 0.3},
    "traditional pop": {"pop": 0.5, "jazz": 0.5},
    "jazz pop": {"jazz": 0.6, "pop": 0.4},
    "sophisti pop": {"pop": 0.7},
    "singer songwriter": {"folk": 0.5, "pop": 0.3},
    "singer/songwriter": {"folk": 0.5, "rock": 0.2, "pop": 0.2},
    "alternative singer/songwriter": {"folk": 0.4, "rock": 0.2, "pop": 0.2},
    "contemporary singer/songwriter": {"pop": 0.4, "folk": 0.4},
    "acoustic": {"folk": 0.4},
    "acoustic rock": {"rock": 0.6, "folk": 0.3},
    "folk rock": {"folk": 0.6, "rock": 0.6},
    "british folk rock": {"folk": 0.6, "rock": 0.5},
    "indie folk": {"folk": 1.0},
    "folk pop": {"folk": 0.6, "pop": 0.5},
    "folk punk": {"rock": 0.6, "folk": 0.5},
    "celtic punk": {"rock": 0.7, "folk": 0.4},
    "gypsy punk": {"rock": 0.7, "folk": 0.4},
    "folk metal": {"metal": 1.0},
    "celtic metal": {"metal": 1.0},
    "folktronica": {"electronic": 0.5, "folk": 0.5},
    "country rock": {"folk": 0.6, "rock": 0.6},
    "alternative country rock": {"folk": 0.6, "rock": 0.6},
    "country pop": {"folk": 0.7, "pop": 0.4},
    "country soul": {"funk": 0.6, "folk": 0.4},
    "country blues": {"blues": 1.0},
    "heartland rock": {"rock": 0.9, "folk": 0.2},
    "roots rock": {"rock": 0.7, "folk": 0.3},
    "blues rock": {"rock": 0.6, "blues": 0.5},
    "punk blues": {"rock": 0.7, "blues": 0.4},
    "british blues": {"blues": 0.5, "rock": 0.5},
    "boogie rock": {"rock": 0.7, "blues": 0.3},
    "desert blues": {"folk": 0.7, "blues": 0.5},
    "african blues": {"folk": 0.7, "blues": 0.5},
    "soul blues": {"blues": 0.6, "funk": 0.5},
    "jazz blues": {"jazz": 0.6, "blues": 0.5},
    "blues gospel": {"blues": 0.6, "funk": 0.4},
    "rhythm & blues": {"funk": 0.7, "blues": 0.3},
    "british rhythm & blues": {"rock": 0.6, "blues": 0.4},
    "early r&b": {"funk": 0.8, "blues": 0.3},
    "contemporary r&b": {"funk": 0.7, "pop": 0.3},
    "alternative r&b": {"funk": 0.8, "pop": 0.2},
    "adult contemporary r&b": {"funk": 0.8, "pop": 0.2},
    "rnb/swing": {"funk": 0.6, "hiphop": 0.4},
    "urban": {"funk": 0.4, "hiphop": 0.2},
    "pop soul": {"funk": 0.7, "pop": 0.4},
    "blue eyed soul": {"funk": 0.6, "pop": 0.5},
    "psychedelic soul": {"funk": 1.0},
    "disco": {"funk": 0.6, "electronic": 0.3, "pop": 0.2},
    "nu disco": {"electronic": 0.6, "funk": 0.4},
    "electro disco": {"electronic": 0.8},
    "hi nrg": {"electronic": 0.7, "pop": 0.3},
    "funktronica": {"electronic": 0.5, "funk": 0.5},
    "synth funk": {"funk": 0.8, "electronic": 0.2},
    "funky breaks": {"electronic": 1.0},
    "funky house": {"electronic": 1.0},
    "funk rock": {"rock": 0.6, "funk": 0.5},
    "funk metal": {"rock": 0.6, "metal": 0.3, "funk": 0.2},
    "jazz funk": {"jazz": 0.5, "funk": 0.6},
    "soul jazz": {"jazz": 0.8, "funk": 0.4},
    "jazz fusion": {"jazz": 1.0},
    "jazz rock": {"rock": 0.5, "jazz": 0.5},
    "crossover jazz": {"jazz": 0.8},
    "acid jazz": {"jazz": 0.4, "funk": 0.4, "electronic": 0.4},
    "future jazz": {"electronic": 0.6, "jazz": 0.4},
    "dark jazz": {"jazz": 0.8, "electronic": 0.2},
    "jazz rap": {"hiphop": 1.0},
    "pop rap": {"hiphop": 0.9, "pop": 0.2},
    "party rap": {"hiphop": 0.8, "pop": 0.2},
    "rap rock": {"rock": 0.5, "hiphop": 0.6},
    "rap metal": {"metal": 0.5, "rock": 0.4, "hiphop": 0.3},
    "hip hop soul": {"funk": 0.6, "hiphop": 0.5},
    "hip house": {"electronic": 0.6, "hiphop": 0.4},
    "trap edm": {"electronic": 1.0},
    "trap soul": {"funk": 0.7, "hiphop": 0.4},
    "grime": {"hiphop": 0.8, "electronic": 0.3},
    "trip hop": {"electronic": 1.0},
    "alternative metal": {"metal": 0.7, "rock": 0.5},
    "nu metal": {"metal": 0.8, "rock": 0.4},
    "stoner metal": {"metal": 0.7, "rock": 0.5},
    "hair metal": {"rock": 0.6, "metal": 0.5},
    "glam metal": {"rock": 0.6, "metal": 0.5},
    "southern metal": {"metal": 0.8, "rock": 0.3},
    "punk metal": {"metal": 0.6, "rock": 0.5},
    "post metal": {"metal": 0.8, "rock": 0.3},
    "blackgaze": {"metal": 0.9},
    "industrial": {"electronic": 0.5, "rock": 0.4},
    "industrial rock": {"rock": 0.8, "electronic": 0.4},
    "industrial metal": {"metal": 0.8, "electronic": 0.2},
    "electro industrial": {"electronic": 0.9},
    "dark wave": {"rock": 0.4, "electronic": 0.5},
    "darkwave": {"rock": 0.4, "electronic": 0.5},
    "dub": {"reggae": 0.8, "electronic": 0.2},
    "ambient dub": {"electronic": 1.0},
    "dub techno": {"electronic": 1.0},
    "ska punk": {"rock": 0.8, "reggae": 0.4},
    "punk/new wave": {"rock": 0.7},
    "reggae rock": {"reggae": 0.6, "rock": 0.5},
    "electro swing": {"electronic": 0.7, "jazz": 0.3},
    "swingbeat": {"funk": 1.0},
    "new jack swing": {"funk": 0.8, "hiphop": 0.2},
    "orchestral": {"classical": 0.5, "soundtracks": 0.4},
    "cinematic classical": {"soundtracks": 0.8, "classical": 0.4},
    "classical crossover": {"classical": 0.7, "pop": 0.3},
    "symphonic rock": {"rock": 1.0},
    "rock opera": {"rock": 1.0},
    "minimalism": {"classical": 0.8},
    "mystical minimalism": {"classical": 0.8},
    "third stream": {"jazz": 0.7, "classical": 0.3},
    "gregorian chant": {"classical": 0.7},
    "new age": {"electronic": 0.4, "other": 0.5},
    "healing": {"other": 0.6},
    "meditation/relaxation": {"other": 0.6},
    "relaxation": {"other": 0.6},
    "ambient": {"electronic": 0.6},
    "drone": {"electronic": 0.4},
    "electronica": {"electronic": 1.0},
    "electro": {"electronic": 0.8},
    "latin rock": {"rock": 0.7, "other": 0.4},
    "latin pop": {"pop": 0.7, "other": 0.4},
    "latin jazz": {"jazz": 1.0},
    "afro cuban jazz": {"jazz": 0.7, "other": 0.5},
    "bossa nova": {"jazz": 0.6, "other": 0.4},
    "cocktail": {"jazz": 0.6},
    "afrobeat": {"funk": 0.7, "folk": 0.4},
    "afro beat": {"funk": 0.7, "folk": 0.4},
    "afro funk": {"funk": 0.7, "folk": 0.4},
    "gospel": {"funk": 0.8},
    "experimental": {},
    "avant garde": {},
    "instrumental": {},
    "leftfield": {"electronic": 0.3},
    "progressive": {},
    "psychedelic": {"rock": 0.3},
    "lo fi": {"rock": 0.3},
    "modern": {"classical": 0.5},
    "contemporary": {"classical": 0.5},
    "abstract": {"electronic": 0.5},
    "minimal": {"electronic": 0.8},
    "noise": {"electronic": 0.3, "rock": 0.3},
    "garage": {"electronic": 0.4},
    "alternative punk": {"rock": 1.0},
    "american underground": {"rock": 0.8},
    "poetry": {"other": 0.5},
    "theme": {"soundtracks": 1.0},
    "cool": {"jazz": 1.0},
    "vocal": {"pop": 0.4, "jazz": 0.2},
    "vocal music": {"pop": 0.3},
    "schlager": {"pop": 1.0},
    "dansband": {"pop": 1.0},
    "jam bands": {"rock": 0.7},
    "jam band": {"rock": 0.7},
    "comedy rock": {"rock": 0.8},
    "bass music": {"electronic": 0.7},
    "worldbeat": {"folk": 0.5},
    "ethnic fusion": {"folk": 0.5},
    "acid": {"electronic": 1.0},
    "afrobeats": {"funk": 0.4, "folk": 0.4},
    "american popular song": {"jazz": 0.5, "pop": 0.4},
    "boogie woogie": {"blues": 0.8, "jazz": 0.3},
    "broken beat": {"electronic": 1.0},
    "country gospel": {"folk": 1.0},
    "euro disco": {"pop": 0.5, "electronic": 0.5},
    "exotica": {"jazz": 0.5},
    "fusion": {"jazz": 1.0},
    "heavy psych": {"rock": 1.0},
    "italo disco": {"pop": 0.5, "electronic": 0.5},
    "neo disco": {"electronic": 0.5, "funk": 0.5},
    "neue deutsche harte": {"metal": 0.7, "electronic": 0.3},
    "new rave": {"rock": 0.5, "electronic": 0.5},
    "new romantic": {"pop": 0.5, "rock": 0.4},
    "post disco": {"funk": 0.6, "electronic": 0.3},
    "slowcore": {"rock": 0.7},
}
# Any other tag: the first of these it fits. (Whole words, unless they end a word.)
_FITS: list[tuple[Genre, re.Pattern[str]]] = [
    (cast(Genre, genre), re.compile(rf"\b(?:{words})\b"))
    for genre, words in (
        (
            "metal",
            r"\w*metal|metalcore|\w*grindcore|deathcore|\w*grind|thrash\w*|djent|nwobhm|crust|"
            r"death 'n' roll|black 'n' roll",
        ),
        (
            "hiphop",
            r"hip hop|hiphop|\w*rap|g funk|gangsta|boom bap|crunk|horrorcore|turntablism|trap|"
            r"hyphy|dirty south|britcore|conscious|thug|drill|rapcore",
        ),
        (
            "electronic",
            r"\w*house|\w*techno|\w*trance|edm|dubstep|jungle|drum (?:and|n|&) bass|breakbeat|"
            r"big beat|breakcore|breaks|idm|ambient|downtempo|downbeat|trip hop|electro\w*|"
            r"synthwave|chillwave|vaporwave|chillout|chiptune|bitpop|glitch|ebm|gabber|"
            r"hardstyle|brostep|rave|eurodance|euro dance|italo dance|eurobeat|bubblegum dance|"
            r"moombah\w*|uk garage|future garage|future bass|2 step|uk funky|complextro|"
            r"plunderphonics|berlin school|musique concrete|hyperpop|liquid funk|footwork|"
            r"new beat|jumpstyle|tribal|speedcore|future funk|power electronics|"
            r"dungeon synth|electroacoustic|minimal synth|hands up|amapiano|livetronica|"
            r"(?:industrial|jersey|baltimore|deconstructed) (?:dance|club)|computer music",
        ),
        (
            "reggae",
            r"reggae|dancehall|ragga|rocksteady|ska|lovers rock|dub|2 tone|calypso|soca",
        ),
        (
            "soundtracks",
            r"soundtracks?|\w* ?scores?|film music|movie themes|tv music|tv soundtracks|musicals?|"
            r"musical theater|cast recordings|show tunes|show/musical|video game music|"
            r"production music",
        ),
        (
            "blues",
            r"blues",
        ),
        (
            "jazz",
            r"jazz|\w*bop|bebop|swing|big band|dixieland|ragtime|modal|modern creative|stride|"
            r"free improvisation|third stream|torch songs|band music",
        ),
        (
            "funk",
            r"funk|soul|r&b|gospel|motown|boogie|quiet storm|doo wop|girl groups|blaxploitation|"
            r"minneapolis sound|go go",
        ),
        (
            "classical",
            r"classical|baroque|choral|opera|symphony|concerto|sonata|oratorio|chamber music|"
            r"romantic|neo romantic|impressionist|medieval|renaissance|modern composition|ballet|"
            r"post modern",
        ),
        (
            "folk",
            r"folk\w*|country|americana|bluegrass|celtic|honky tonk|cowboy|western swing|cajun|"
            r"\w*african?|afro|malian|mbalax|nigerian|senegalese|township|highlife|soukous|"
            r"traditions|traditional|klezmer|flamenco|fado|nordic|protest songs|hindustani|"
            r"romani|polka|stomp and holler|neofolk|spirituals|irish|world|"
            r"tex mex|work songs|nashville sound",
        ),
        (
            "rock",
            r"\w*rock|\w*punk|rock & roll|rock and roll|rockabilly|psychobilly|grunge|shoegaze|"
            r"emo|emocore|screamo|post hardcore|hardcore|slowcore|sadcore|aor|new wave|no wave|"
            r"post punk|garage|prog|glam|goth|gothic|surf|merseybeat|british invasion|freakbeat|"
            r"beat music|beat|psychedelia|krautrock|madchester|new romantic|riot grrrl|mod|oi|"
            r"bar band|noisecore|coldwave|deathrock|mathcore|ethereal|proto punk|"
            r"guitar virtuoso|c 86",
        ),
        (
            "pop",
            r"\w*pop|chanson|bubblegum|teen pop|ye ye|music hall|brill building|vocal pop|"
            r"swedish pop/rock",
        ),
        (
            "other",
            r"latin|salsa|cumbia|bolero|son|rumba|mambo|samba|tango|bachata|merengue|bossanova|"
            r"cubano?|mariachi|ranchera|mpb|reggaeton|comedy|parody|humor|spoken word|"
            r"non music|audiobook|field recording|nature|nature sounds|interview|education\w*|"
            r"nursery rhymes|story|brass band|military|marches",
        ),
    )
]
# How much an analyser's label can be trusted: what it says of anything quiet, or odd.
_UNSURE = {"Ambient": 0.4, "Experimental": 0.35, "Drone": 0.4, "Dark Ambient": 0.5}
_UNSURE |= {"Modern Classical": 0.5, "Downtempo": 0.7, "Tropical House": 0.5, "Leftfield": 0.5}
# The analyser's top-level genres (Discogs'), for a label its style alone doesn't settle.
_TOPS: dict[str, Genre] = {
    "Rock": "rock",
    "Pop": "pop",
    "Electronic": "electronic",
    "Hip Hop": "hiphop",
    "Funk / Soul": "funk",
    "Blues": "blues",
    "Jazz": "jazz",
    "Classical": "classical",
    "Folk, World, & Country": "folk",
    "Reggae": "reggae",
    "Stage & Screen": "soundtracks",
}
# Different names for one style, as the analyser's list has them.
_SAME = {
    "progressive rock": "prog rock",
    "gothic rock": "goth rock",
    "rock and roll": "rock & roll",
    "punk rock": "punk",
    "britpop": "brit pop",
    "drum and bass": "drum n bass",
    "conscious hip hop": "conscious",
    "gangsta rap": "gangsta",
    "bebop": "bop",
    "jazz fusion": "fusion",
    "p funk": "p.funk",
    "glam rock": "glam",
    "thrash metal": "thrash",
}
# The genres' own names: no style of them. (These others are, when nothing says more.)
_GENRE_NAMES = {"rock", "metal", "pop", "electronic", "hip hop", "jazz", "blues", "classical"}
_PLAIN_STYLES = {"soul", "funk", "folk", "country", "reggae", "soundtrack", "soundtracks"}
_CASED = {"idm": "IDM", "edm": "EDM", "uk": "UK", "r&b": "R&B", "ebm": "EBM", "aor": "AOR"}
_CASED |= {"härte": "Härte"}


def _plain(name: str) -> str:
    """A tag's name to look up: small letters with no accents, and spaces for hyphens."""
    bare = unicodedata.normalize("NFKD", name.lower())
    plain = "".join(c for c in bare if not unicodedata.combining(c)).replace("-", " ")
    plain = plain.replace("rock 'n' roll", "rock & roll").replace("alt. ", "alternative ")
    return " ".join(plain.split())


@lru_cache(maxsize=8192)
def says(name: str) -> tuple[tuple[Genre, float], ...]:
    """How much a tag speaks for each genre: nothing for one that isn't a genre's name."""
    plain = _plain(name)
    known: dict[Any, float] | None = _SAYS.get(plain)  # (by genre)
    if known is None and "," in plain and "&" not in plain:  # (several, in one tag)
        known = defaultdict(float)
        parts = [part for part in plain.split(",") if part.strip()]
        for part in parts:
            for genre, much in says(part):
                known[genre] += much / len(parts)
    if known is None:
        known = next(({genre: 1.0} for genre, words in _FITS if words.search(plain)), {})
    return tuple((cast(Genre, genre), much) for genre, much in known.items())


def _heard(label: str) -> dict[Genre, float]:
    """How much one of the analyser's labels ("Rock---Doom Metal") speaks for each genre."""
    top, _, style = label.partition("---")
    home = _TOPS.get(top, "other")
    sure = _UNSURE.get(style, 1.0) if top == "Electronic" else 1.0
    if home in ("electronic", "hiphop", "classical", "folk", "reggae", "soundtracks", "jazz"):
        # ("Electronic---Synth-pop" is Pop too.)
        shared = dict(says(style)) if home == "electronic" else {}
        if "pop" in shared:
            return {genre: much * sure for genre, much in shared.items()}
        return {home: sure}
    return dict(says(style)) or {home: sure}


def _shares(scores: dict[Genre, float]) -> dict[Genre, float]:
    total = sum(scores.values())
    return {genre: score / total for genre, score in scores.items()} if total > 0 else {}


def _add(total: dict[Genre, float], more: Iterable[tuple[Genre, float]], by: float = 1.0) -> None:
    for genre, much in more:
        total[genre] = total.get(genre, 0.0) + much * by


def genres_of(
    tagged: Sequence[Iterable[str]], heard: Iterable[Any]
) -> tuple[tuple[Genre, ...], str | None]:
    """An artist's genres, the main one first, and the style that says most of them.

    `tagged`: the genre and style tags of each of their albums, and their own as one more;
    `heard`: the analyser's likeliest styles of all their tracks ([["Rock---Doom Metal",
    0.62], ...])."""
    tags: dict[Genre, float] = {}
    named: Counter[str] = Counter()
    names: dict[str, str] = {}
    enough = 0.0
    for album in tagged:
        one: dict[Genre, float] = {}
        # (Once each: "EDM" and "Edm" are the same tag.)
        said = {_SAME.get(_plain(name), _plain(name)): name for name in sorted(set(album))}
        for name in said.values():
            _add(one, says(name))
        if one:
            # (An album with next to nothing said of it counts for less.)
            weight = min(1.0, sum(one.values()))
            enough += weight
            _add(tags, _shares(one).items(), weight)
            for key, name in said.items():
                named[key] += 1
                names.setdefault(key, name)
    sound: dict[Genre, float] = {}
    styles: dict[str, float] = defaultdict(float)
    for entry in heard:
        try:
            label, score = str(entry[0]), float(entry[1])
        except IndexError, TypeError, ValueError:
            continue
        _add(sound, _heard(label).items(), score)
        style = label.partition("---")[2] or label
        key = _plain(style)
        styles[key] += score
        names[key] = style  # (the analyser's own spelling, where there's one)
    much = min(1.0, enough / TAGS_ENOUGH) * TAGS_COUNT
    total: dict[Genre, float] = {}
    _add(total, _shares(tags).items(), much)
    _add(total, _shares(sound).items())
    shares = _shares(total)
    if not shares:
        return ("other",), None
    order = sorted(shares, key=lambda genre: (-shares[genre], genre))
    least = max(shares[order[0]] * SECOND, SECOND_LEAST)
    genres = tuple(g for g in order if g == order[0] or shares[g] >= least)[:MOST_GENRES]
    return genres, _style(genres[0], named, styles, names)


def broad(genre: Genre) -> str:
    """The soniverse's genre for it: one of eight, or Other (humpback.soniverse.GENRES)."""
    return {"metal": "rock", "blues": "funk", "reggae": "other", "soundtracks": "other"}.get(
        genre, genre
    )


def _style(
    genre: Genre, named: Counter[str], heard: dict[str, float], names: dict[str, str]
) -> str | None:
    """The style said and heard most, of those that are the genre's most of all."""
    most_named, most_heard = sum(named.values()) or 1, sum(heard.values()) or 1
    best: dict[str, float] = {}
    for key in {*named, *heard}:
        speaks = dict(says(key))
        # (Not one said of nearly anything, nor several in one tag, nor the genre's own name.)
        if speaks.get(genre, 0.0) < 0.5 or speaks[genre] < max(speaks.values()):
            continue
        if key in _GENRE_NAMES or re.search(r"[,/+]", key):
            continue
        much = 2 * named[key] / most_named + heard.get(key, 0.0) / most_heard
        best[key] = much * (0.4 if key in _PLAIN_STYLES else 1.0)
    if not best:
        return None
    name = names[max(best, key=lambda key: (best[key], key))]
    return " ".join(_CASED.get(word.lower(), word) for word in name.split(" "))
