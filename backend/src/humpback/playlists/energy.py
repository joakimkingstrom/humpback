"""How calm or loud a song is, for the DJ dials: worked out from the moods, styles and genres
the library has for it, its album and its artist (there's no tempo or loudness to go on).

Each known word has a score from -1 (very calm) to 1 (fast and loud). An item's energy is the
weighted mean of its words' scores (moods count more than styles and genres, which say less
about a single record); a song's is its own, its album's and its artist's, weighted the same
way. Words not listed say nothing, and a song none of whose words are listed has no energy
(None).
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

MOODS: dict[str, float] = {
    # Calm
    "peaceful": -1.0, "calm": -1.0, "calm/peaceful": -1.0, "soothing": -1.0, "tranquil": -1.0,
    "serene": -1.0, "meditative": -1.0, "relaxed": -0.9, "relaxing": -0.9, "quiet": -0.9,
    "gentle": -0.9, "soft": -0.9, "sleepy": -1.0, "delicate": -0.8, "mellow": -0.8,
    "laid-back/mellow": -0.8, "laid-back": -0.7, "pastoral": -0.8, "dreamy": -0.7,
    "ethereal": -0.7, "tender": -0.7, "intimate": -0.7, "plaintive": -0.6, "sparse": -0.6,
    "reflective": -0.6, "introspective": -0.6, "wistful": -0.5, "melancholy": -0.5,
    "somber": -0.5, "sentimental": -0.5, "atmospheric": -0.5, "smooth": -0.4, "elegant": -0.4,
    "refined": -0.4, "warm": -0.4, "bittersweet": -0.4, "romantic": -0.4, "yearning": -0.4,
    "lush": -0.3, "sensual": -0.3, "sophisticated": -0.3, "gloomy": -0.3, "hypnotic": -0.3,
    "druggy": -0.2, "cool": -0.2, "nocturnal": -0.4, "lazy": -0.7, "detached": -0.3,
    # In between
    "trippy": 0.0, "sexy": 0.1, "earnest": 0.0, "whimsical": 0.1, "quirky": 0.2,
    "cheerful": 0.3, "playful": 0.3, "happy": 0.3, "bright": 0.3, "theatrical": 0.3,
    "ominous": 0.3, "confident": 0.4, "fun": 0.4, "humorous": 0.3, "paranoid": 0.4,
    "joyous": 0.5, "tense/anxious": 0.5, "tense": 0.5, "anxious": 0.5, "swaggering": 0.5,
    "freewheeling": 0.5, "hedonistic": 0.5, "sarcastic": 0.3, "snide/sarcastic": 0.3,
    # Lively to loud
    "lively": 0.6, "upbeat": 0.6, "triumphant": 0.6, "gritty": 0.6, "celebratory": 0.6,
    "party/celebratory": 0.6, "nihilistic": 0.6, "exuberant": 0.7, "rollicking": 0.7,
    "powerful": 0.7, "brash": 0.7, "rebellious": 0.7, "urgent": 0.7, "euphoric": 0.7,
    "menacing": 0.7, "malevolent": 0.7, "anthemic": 0.7, "driving": 0.8, "rousing": 0.8,
    "boisterous": 0.8, "bombastic": 0.8, "kinetic": 0.8, "confrontational": 0.8,
    "energetic": 0.9, "rowdy": 0.9, "raucous": 0.9, "fiery": 0.9, "intense": 0.9,
    "volatile": 0.9, "manic": 0.9, "harsh": 0.9, "aggressive": 1.0, "angry": 1.0,
    "hostile": 1.0, "visceral": 1.0, "frenetic": 1.0, "explosive": 1.0, "fierce": 1.0,
}  # fmt: skip

STYLES: dict[str, float] = {
    # Calm
    "ambient": -1.0, "dark ambient": -0.8, "new age": -0.9, "easy listening": -0.8,
    "slowcore": -0.8, "sadcore": -0.7, "chill-out": -0.7, "chillout": -0.7, "lounge": -0.6,
    "downtempo": -0.6, "bossa nova": -0.6, "smooth jazz": -0.6, "drone": -0.6,
    "acoustic": -0.5, "dream pop": -0.5, "lullabies": -1.0, "meditation": -1.0,
    "minimalism": -0.6, "modern classical": -0.5, "contemporary classical": -0.4,
    "chamber music": -0.5, "piano": -0.5, "folk": -0.4, "singer/songwriter": -0.4,
    "contemporary folk": -0.4, "trip hop": -0.4, "quiet storm": -0.6, "soft rock": -0.4,
    "vocal jazz": -0.4, "cool jazz": -0.4, "indie folk": -0.4, "chamber pop": -0.3,
    "lo-fi": -0.3, "ballads": -0.6,
    # Lively to loud
    "post-rock": 0.0, "shoegaze": 0.1, "psychedelic rock": 0.3, "rock": 0.4, "emo": 0.4,
    "funk": 0.5, "disco": 0.5, "house": 0.5, "dance": 0.6, "electro": 0.6, "trance": 0.6,
    "rock & roll": 0.6, "rockabilly": 0.6, "ska": 0.6, "stoner rock": 0.6, "doom metal": 0.6,
    "techno": 0.7, "garage rock": 0.7, "grunge": 0.7, "pop punk": 0.7, "stoner metal": 0.7,
    "alternative metal": 0.8, "hard rock": 0.8, "industrial": 0.8, "sludge": 0.8,
    "sludge metal": 0.8, "big beat": 0.8, "dubstep": 0.8, "post-hardcore": 0.8,
    "ska-punk": 0.8, "heavy metal": 0.9, "metal": 0.9, "punk": 0.9, "punk rock": 0.9,
    "noise rock": 0.9, "noise": 0.9, "drum'n'bass": 0.9, "drum & bass": 0.9,
    "drum and bass": 0.9, "jungle": 0.9, "nu metal": 0.9, "rap-metal": 0.9, "rap metal": 0.9,
    "speed metal": 1.0, "thrash": 1.0, "thrash metal": 1.0, "death metal": 1.0,
    "black metal": 1.0, "grindcore": 1.0, "hardcore punk": 1.0, "metalcore": 1.0,
    "hardstyle": 1.0, "gabber": 1.0, "powerviolence": 1.0, "crust punk": 1.0,
}  # fmt: skip

# How much each kind of word, and each of the song's items, counts.
KIND_WEIGHT = {"mood": 1.0, "style": 0.6, "genre": 0.6}
ITEM_WEIGHT = {"track": 1.5, "album": 1.0, "artist": 0.7}


def word_score(kind: str, name: str) -> float | None:
    """A word's score, or None for words that say nothing about it."""
    word = name.strip().lower()
    table = MOODS if kind == "mood" else STYLES
    if word in table:
        return table[word]
    # "Calm/Peaceful": the parts, if the whole isn't listed.
    parts = [table[p.strip()] for p in word.split("/") if p.strip() in table]
    return sum(parts) / len(parts) if parts else None


def item_energy(words: list[tuple[str, str]]) -> float | None:
    """An item's energy from its (kind, name) words, or None when none of them are known."""
    total = weight = 0.0
    for kind, name in words:
        score = word_score(kind, name)
        if score is not None and kind in KIND_WEIGHT:
            total += score * KIND_WEIGHT[kind]
            weight += KIND_WEIGHT[kind]
    return total / weight if weight else None


def song_energy(track: float | None, album: float | None, artist: float | None) -> float | None:
    """A song's energy from its own, its album's and its artist's (any of them None)."""
    parts = [
        (value, ITEM_WEIGHT[which])
        for value, which in ((track, "track"), (album, "album"), (artist, "artist"))
        if value is not None
    ]
    if not parts:
        return None
    return sum(v * w for v, w in parts) / sum(w for _, w in parts)


_WORDS = """
    SELECT it.item_key, t.kind, t.name
    FROM item_tags it
    JOIN tags t ON t.id = it.tag_id
    WHERE it.library_id = :library_id AND it.item_key = ANY(:keys)
      AND t.kind IN ('mood', 'style', 'genre')
"""


async def energies(db: AsyncSession, library_id: int, keys: list[int]) -> dict[int, float]:
    """The energy of each of these items (tracks, albums, artists) that has one."""
    if not keys:
        return {}
    words: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for key, kind, name in await db.execute(
        text(_WORDS), {"library_id": library_id, "keys": list(set(keys))}
    ):
        words[key].append((kind, name))
    out: dict[int, float] = {}
    for key, found in words.items():
        energy = item_energy(found)
        if energy is not None:
            out[key] = energy
    return out
