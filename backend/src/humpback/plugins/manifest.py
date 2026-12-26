"""A plugin's manifest: what it is, what it asks, and how its answer maps onto a kind's fields.

Checked whole when it's added, so a plugin that's in use is always one that made sense: the
address is https, to a host it names, with only the placeholders its kind has; every field it
maps is one of its kind's; and the fields a kind needs are there.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from humpback.plugins import paths

FORMAT = 1  # `humpback_plugin`: this file's format
Kind = Literal["gigs", "album_rating", "lyrics", "text", "news", "picture"]
KINDS: tuple[Kind, ...] = ("gigs", "album_rating", "lyrics", "text", "news", "picture")
# What a picture plugin's pictures are, and what it's asked by for them.
Pictures = Literal["cover", "header", "logo"]
PICTURES_BY: dict[str, str] = {"cover": "album", "header": "artist", "logo": "artist"}

# Each kind's fields: name -> (type, needed). The types are checked as each answer comes in
# (humpback.plugins.kinds).
FieldType = Literal["text", "date", "datetime", "number", "url", "bool", "texts", "long_text"]
FIELDS: dict[str, dict[str, tuple[FieldType, bool]]] = {
    "gigs": {
        "title": ("text", True),
        "starts": ("date", True),  # a date, or a date and time
        "ends": ("date", False),
        "venue": ("text", False),
        "city": ("text", False),
        "region": ("text", False),
        "country": ("text", False),
        "latitude": ("number", False),
        "longitude": ("number", False),
        "link": ("url", False),
        "tickets": ("url", False),
        "performers": ("texts", False),  # who's on (by place: matched to followed artists)
        "cancelled": ("bool", False),
    },
    "album_rating": {
        "rating": ("number", True),
        "votes": ("number", False),
        "link": ("url", False),
    },
    "lyrics": {
        "synced": ("long_text", False),  # LRC, with [mm:ss.xx] times
        "plain": ("long_text", False),
        "instrumental": ("bool", False),
        "link": ("url", False),
    },
    "text": {
        "text": ("long_text", True),
        "language": ("text", False),
        "licence": ("text", False),
        "link": ("url", False),
    },
    "news": {
        "title": ("text", True),
        "link": ("url", True),
        "published": ("datetime", True),
        "summary": ("text", False),
        "image": ("url", False),
        "id": ("text", False),  # (the story's own; else its link)
    },
    "picture": {
        "url": ("url", True),  # (https, on one of the plugin's hosts: others are left out)
        "thumb": ("url", False),  # a smaller one to show while choosing
        "width": ("number", False),
        "height": ("number", False),
        "label": ("text", False),
    },
}

# What can be put into the address and headers, by kind (and, for gigs, by what it's asked
# for). Values are URL-encoded where they go into the address.
PLACE = ("place.latitude", "place.longitude", "place.radius_km", "date.from", "date.to")
PLACEHOLDERS: dict[str, tuple[str, ...]] = {
    "gigs:artist": ("artist.name", "artist.mbid", *PLACE),
    "gigs:place": PLACE,
    "album_rating:album": ("album.mbid", "album.title", "artist.name", "artist.mbid"),
    "lyrics:track": (
        "track.title",
        "track.mbid",
        "track.duration_s",
        "artist.name",
        "artist.mbid",
        "album.title",
    ),
    "text:artist": ("artist.name", "artist.mbid"),
    "text:album": ("album.mbid", "album.title", "artist.name", "artist.mbid"),
    "news:all": ("date.from",),
    "picture:artist": ("artist.name", "artist.mbid"),
    "picture:album": ("album.mbid", "album.title", "artist.name", "artist.mbid"),
}
KEY = "key"
_PLACEHOLDER = re.compile(r"\{([a-z_.]+)\}")
_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")

Text = Annotated[str, Field(min_length=1, max_length=120)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Key(_Strict):
    """The plugin needs a key of the admin's own (an API key), put where `{key}` is."""

    label: Text = Field(description='What the source calls it: "API key".')
    where: str | None = Field(default=None, max_length=300, description="Where to get one (https).")


class Ask(_Strict):
    url: str = Field(max_length=1000, description="https, to one of `hosts`, with placeholders.")
    headers: dict[str, Annotated[str, Field(max_length=300)]] = Field(
        default_factory=dict, max_length=8
    )
    by: Literal["artist", "place", "album", "track", "all"] = Field(
        description="What one request is for: an album for album_rating, a track for lyrics, "
        "an artist or an album for text, everything at once for news (`all`, every hour), an "
        "album for covers and an artist for headers and logos (picture); for "
        "gigs, an artist (one request each) or a place (everything near it, matched to the "
        "artists followed by the performers' names)."
    )
    most_per_day: int = Field(
        default=500, ge=1, le=5000, description="Requests a day, at most (Humpback's cap)."
    )


class Answer(_Strict):
    items: str | list[Annotated[str, Field(max_length=200)]] | None = Field(
        default=None,
        max_length=200,
        description="Where the list of results is (JSONPath), or several places, each a "
        "result or a list of them (at most ten). Left out: the answer is one.",
    )
    fields: dict[str, Annotated[str, Field(max_length=200)]] = Field(
        description="Each of the kind's fields, and where it is in a result (JSONPath)."
    )
    out_of: float | None = Field(
        default=None, gt=0, le=1000, description="album_rating: the best rating there is."
    )
    pictures: Pictures | None = Field(
        default=None,
        description="picture: what its pictures are: album covers, or artists' header "
        "pictures or logos.",
    )


class Shared(_Strict):
    may_pass_on: bool = Field(
        default=False, description="Whether the source's terms let its data go to others."
    )
    terms: str | None = Field(default=None, max_length=300)


class Manifest(_Strict):
    humpback_plugin: Literal[1]
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")
    name: Text
    version: str = Field(min_length=1, max_length=20)
    author: Text
    about: str = Field(default="", max_length=300, description="What it is, in a sentence.")
    homepage: str | None = Field(default=None, max_length=300)
    kind: Kind
    hosts: list[str] = Field(min_length=1, max_length=5)
    key: Key | None = None
    ask: Ask
    answer: Answer
    shared: Shared = Field(default_factory=Shared)
    attribution: Text = Field(description='As shown with what it found: "Gigs from …".')

    @model_validator(mode="after")
    def _makes_sense(self) -> Manifest:
        problems = list(_problems(self))
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def source(self) -> str:
        """Its name where what it found is kept ("plugin:<id>")."""
        return f"plugin:{self.id}"


def _https(url: str | None) -> bool:
    return url is None or urlsplit(url).scheme == "https"


def _problems(m: Manifest) -> list[str]:
    out: list[str] = []
    for host in m.hosts:
        if host != host.lower() or not _HOST.match(host):
            out.append(f'"{host}" isn\'t a host name')
    if not _https(m.homepage) or not _https(m.key.where if m.key else None):
        out.append("its addresses must start with https://")
    parts = urlsplit(_PLACEHOLDER.sub("x", m.ask.url))
    if parts.scheme != "https":
        out.append("ask.url must start with https://")
    elif (parts.hostname or "") not in m.hosts or parts.port not in (None, 443):
        out.append("ask.url must go to one of hosts")
    if parts.username or parts.password:
        out.append("ask.url can't have a user name or password in it")
    by = f"{m.kind}:{m.ask.by}"
    if by not in PLACEHOLDERS:
        out.append(f'a {m.kind} plugin can\'t ask by "{m.ask.by}"')
    allowed = set(PLACEHOLDERS.get(by, ())) | ({KEY} if m.key else set())
    for where in (m.ask.url, *m.ask.headers.values()):
        for name in _PLACEHOLDER.findall(where):
            if name not in allowed:
                out.append(f"{{{name}}} can't be used here")
    if m.key and not any(f"{{{KEY}}}" in where for where in (m.ask.url, *m.ask.headers.values())):
        out.append("it has a key, but {key} isn't in ask.url or a header")
    for header in m.ask.headers:
        if header.lower() in ("host", "cookie", "content-length", "transfer-encoding"):
            out.append(f"the {header} header can't be set")
    fields = FIELDS[m.kind]
    for name in m.answer.fields:
        if name not in fields:
            out.append(f'"{name}" isn\'t a field of {m.kind}')
    for name, (_, needed) in fields.items():
        if needed and name not in m.answer.fields:
            out.append(f'the field "{name}" is needed')
    items = m.answer.items if isinstance(m.answer.items, list) else [m.answer.items]
    if len(items) > 10 or not items:
        out.append("answer.items can be one to ten places")
    for path in (*items, *m.answer.fields.values()):
        if path is not None and (problem := paths.problem(path)):
            out.append(problem)
    if m.kind == "album_rating" and m.answer.out_of is None:
        out.append("answer.out_of is needed: the best rating there is")
    if m.kind == "lyrics" and not {"synced", "plain"} & set(m.answer.fields):
        out.append('the field "synced" or "plain" is needed')
    if m.kind == "gigs" and m.answer.items is None:
        out.append("answer.items is needed: where the list of gigs is")
    if m.kind == "news" and m.answer.items is None:
        out.append("answer.items is needed: where the list of stories is")
    if m.kind == "picture":
        if m.answer.pictures is None:
            out.append("answer.pictures is needed: cover, header, or logo")
        elif m.ask.by != PICTURES_BY[m.answer.pictures]:
            out.append(
                f'a plugin with {m.answer.pictures} pictures asks by "'
                f'{PICTURES_BY[m.answer.pictures]}"'
            )
    elif m.answer.pictures is not None:
        out.append("answer.pictures is only for picture plugins")
    return out


class ManifestError(ValueError):
    """Not a manifest Humpback can use, with each reason."""


def read(text: str | bytes) -> tuple[Manifest, str]:
    """The manifest in a file, and the file's SHA-256 (what pins it). Raises ManifestError."""
    raw = text.encode() if isinstance(text, str) else text
    if len(raw) > 64 * 1024:
        raise ManifestError("A plugin's file can be 64 KB at most.")
    try:
        data: Any = json.loads(raw)
    except ValueError as exc:
        raise ManifestError(f"It isn't JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ManifestError("It isn't a plugin: the file should hold one JSON object.")
    if data.get("humpback_plugin") != FORMAT:
        raise ManifestError(f'It isn\'t a plugin of this format ("humpback_plugin": {FORMAT}).')
    try:
        manifest = Manifest.model_validate(data)
    except ValidationError as exc:
        raise ManifestError(_said(exc)) from exc
    return manifest, hashlib.sha256(raw).hexdigest()


def _said(exc: ValidationError) -> str:
    """Pydantic's errors as one line each: where, and what's wrong."""
    lines = []
    for error in exc.errors():
        where = ".".join(str(p) for p in error["loc"])
        message = str(error["msg"]).removeprefix("Value error, ")
        lines.append(f"{where}: {message}" if where else message)
    return "\n".join(lines)


def schema() -> dict[str, Any]:
    """The manifest's JSON Schema, for people writing one."""
    return Manifest.model_json_schema()
