"""Plugins an admin added (humpback.plugins): each one's manifest, as added, and its key."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import Boolean, Date, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base


class Plugin(Base):
    """A plugin: its manifest as it was added (pinned by the file's SHA-256), whether it's
    on, the admin's key for it (encrypted, purpose "plugin_key"), and the day's requests."""

    __tablename__ = "plugins"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # the manifest's id
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB)
    sha256: Mapped[str] = mapped_column(String(64))
    # Where it came from: "index" (the plugin index), "address" (a link), or "file".
    origin: Mapped[str] = mapped_column(String(8))
    origin_url: Mapped[str | None] = mapped_column(Text)
    on: Mapped[bool] = mapped_column(Boolean, server_default="false")
    key_enc: Mapped[str | None] = mapped_column(Text)
    added_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # The last time it was asked, and what went wrong then (None: it answered).
    asked_at: Mapped[dt.datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    # Requests made on `used_on` (the day, UTC), against the manifest's most_per_day.
    used_on: Mapped[dt.date | None] = mapped_column(Date)
    used: Mapped[int] = mapped_column(Integer, server_default="0")
