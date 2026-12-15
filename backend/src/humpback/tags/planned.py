"""A tag change worked out before anything is written (cover tags, MusicBrainz releases): one
field of one file, from what it is to what it's to be."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class Planned:
    media_file_id: int
    path: str
    item_key: int
    field: str
    old_value: Any
    new_value: Any
    old_unknown: bool = False  # scanned before this field was read


def split_number(value: Any) -> tuple[int | None, str | None]:
    """ "2/12" -> (2, "12")."""
    if not value:
        return None, None
    head, _, total = str(value).partition("/")
    try:
        return int(head), (total or None)
    except ValueError:
        return None, None
