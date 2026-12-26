"""A plugin's results as its kind's fields, each checked: text is plain and short, addresses
are http(s), numbers are numbers, dates are dates. A result without a field its kind needs
is left out, and so is a picture that isn't on one of the plugin's hosts over https."""

from __future__ import annotations

import datetime as dt
import email.utils
import math
import re
from typing import Any
from urllib.parse import urlsplit

from humpback.plugins import paths
from humpback.plugins.manifest import FIELDS, FieldType, Manifest

MOST_RESULTS = 500  # read from one answer
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_TIME = re.compile(r"T?(\d{2}):(\d{2})")


def _text(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    text = " ".join(_CONTROL.sub(" ", str(value)).split())
    return text[:300] or None


LONGEST = 20_000  # letters kept of a long text (lyrics, a biography)
_HTML = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(\s[^<>]*)?/?>")


def _long_text(value: Any) -> str | None:
    """Text with its lines kept (lyrics, a biography): never HTML, which is refused."""
    if not isinstance(value, str):
        return None
    text = value.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    if _HTML.search(text):
        return None
    text = _CONTROL.sub(" ", text)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.split("\n")))
    return text.strip()[:LONGEST] or None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if math.isfinite(number) else None


def _url(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 1000:
        return None
    parts = urlsplit(value.strip())
    return value.strip() if parts.scheme in ("http", "https") and parts.hostname else None


def _date(value: Any) -> tuple[dt.date, str | None] | None:
    """A date, and its time ("20:00") when it has one."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        at = dt.datetime.fromtimestamp(value / 1000 if value > 1e11 else value, dt.UTC)
        return at.date(), at.strftime("%H:%M")
    if not isinstance(value, str):
        return None
    text = value.strip()
    try:
        day = dt.date.fromisoformat(text[:10])
    except ValueError:
        return None
    time = _TIME.match(text[10:].strip())
    return day, f"{time[1]}:{time[2]}" if time else None


def _datetime(value: Any) -> dt.datetime | None:
    """A moment, in UTC when it says no zone: seconds (or milliseconds) since 1970, ISO 8601,
    or as RSS has it ("Tue, 24 Dec 2026 09:30:00 GMT")."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return dt.datetime.fromtimestamp(value / 1000 if value > 1e11 else value, dt.UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        found = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            found = email.utils.parsedate_to_datetime(text)
        except TypeError, ValueError:
            return None
    return found if found.tzinfo else found.replace(tzinfo=dt.UTC)


def _bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "yes", "no"):
        return value.strip().lower() in ("true", "yes")
    return None


def _texts(value: Any) -> list[str] | None:
    items = value if isinstance(value, list) else [value]
    out = [t for item in items[:50] if (t := _text(item))]
    return out or None


CHECKS: dict[FieldType, Any] = {
    "text": _text,
    "number": _number,
    "url": _url,
    "date": _date,
    "datetime": _datetime,
    "bool": _bool,
    "texts": _texts,
    "long_text": _long_text,
}


def results(manifest: Manifest, answer: Any) -> list[dict[str, Any]]:
    """Each result in an answer, as the kind's checked fields."""
    items = manifest.answer.items
    if items is None:
        found = [answer]
    else:
        found = [
            r
            for path in ([items] if isinstance(items, str) else items)
            for r in paths.find(answer, path)
        ]
    out = []
    for result in found[:MOST_RESULTS]:
        if (values := fields_of(manifest, result)) is not None:
            out.append(values)
    return out


def _on_hosts(manifest: Manifest, url: Any) -> bool:
    """A picture's address: https, on one of the plugin's hosts (as all it asks)."""
    if not isinstance(url, str):
        return False
    parts = urlsplit(url)
    return (
        parts.scheme == "https" and parts.hostname in manifest.hosts and parts.port in (None, 443)
    )


def fields_of(manifest: Manifest, result: Any) -> dict[str, Any] | None:
    values = _fields_of(manifest, result)
    if values is None or manifest.kind != "picture":
        return values
    if not _on_hosts(manifest, values["url"]):
        return None
    if "thumb" in values and not _on_hosts(manifest, values["thumb"]):
        del values["thumb"]
    return values


def _fields_of(manifest: Manifest, result: Any) -> dict[str, Any] | None:
    values: dict[str, Any] = {}
    for name, (kind, needed) in FIELDS[manifest.kind].items():
        path = manifest.answer.fields.get(name)
        if path is None:
            value = None
        elif kind == "texts":
            # A list at the path ("$.performers"), or each value a `[*]` finds.
            found = paths.find(result, path)
            value = _texts(found[0] if len(found) == 1 else found)
        else:
            value = CHECKS[kind](paths.first(result, path))
        if value is None and needed:
            return None
        if value is not None:
            values[name] = value
    return values


def rating_out_of_ten(manifest: Manifest, values: dict[str, Any]) -> float | None:
    """An album_rating's rating on Humpback's scale (0 to 10), or None when it's outside the
    plugin's own."""
    best = manifest.answer.out_of or 0
    rating = values.get("rating")
    if not isinstance(rating, float) or not best or not 0 < rating <= best:
        return None
    return round(rating / best * 10, 2)
