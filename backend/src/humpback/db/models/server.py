"""Server stats (humpback.server_stats): what the machine and Humpback's containers use, minute
by minute; the audio each person was sent, day by day; and what's playing now."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import BigInteger, Date, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base

__all__ = ["Backup", "NowPlaying", "PlayerCommand", "ServerSample", "StreamUse"]


class ServerSample(Base):
    """One minute of one part: "machine" (the whole machine's CPU and memory), a container
    of Humpback's ("web", "worker", "analyser": its own CPU, as a share of the machine, and
    memory), "database" and "media" (how fast they answered; the media service's files
    open), "cloudflare" (requests that came through it, and where), "cloudflared" (its
    tunnel's connections) or "tailscale" (the bytes it has sent since it started, as a
    running `total`). The web app's `slow_ms`: the longest anything waited for it that
    minute (humpback.server_stats.busy). `sent`: the audio sent that minute (bytes).
    Several processes add to the same minute: the counts (and files open) are summed, the
    rest is the highest. Kept for three days."""

    __tablename__ = "server_samples"

    at: Mapped[dt.datetime] = mapped_column(primary_key=True)  # the minute it started
    part: Mapped[str] = mapped_column(String(16), primary_key=True)
    cpu: Mapped[float | None] = mapped_column(Float)  # percent of the whole machine
    memory: Mapped[int | None] = mapped_column(BigInteger)  # bytes in use
    memory_total: Mapped[int | None] = mapped_column(BigInteger)
    sent: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    requests: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    typical_ms: Mapped[float | None] = mapped_column(Float)  # the median
    slow_ms: Mapped[float | None] = mapped_column(Float)  # the 95th percentile
    open: Mapped[int | None] = mapped_column(Integer)  # files open now
    connections: Mapped[int | None] = mapped_column(Integer)  # the tunnel's
    total: Mapped[int | None] = mapped_column(BigInteger)  # a running counter, as it was
    note: Mapped[str | None] = mapped_column(Text)


class StreamUse(Base):
    """The audio a person was sent in a day (bytes): for Top listeners. Kept for good."""

    __tablename__ = "stream_use"

    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    bytes: Mapped[int] = mapped_column(BigInteger, default=0)


class NowPlaying(Base):
    """What one of a person's players is doing, as it last said (the player's timeline, about
    every 15 seconds while it plays) or, for a Subsonic app, as it last asked for a track.
    `streams`: the quality each of its last few tracks was sent in ({item key: target, null
    for the original}). For remote control (humpback.player.commands): its `volume` and
    `muted`, whether it can start sound without a click (`can_start`), the queue version it
    holds, what it is (`kind`: browser, desktop or phone) and when its line was last seen open
    (`line_seen_at`; cleared as it closes). `fades`: for a broadcast's listeners, how the next
    track will start (`handover`) and how this one was skipped to (`skipped`). Gone a day
    after it last said anything."""

    __tablename__ = "now_playing"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    player: Mapped[str] = mapped_column(String(80), primary_key=True)
    library_id: Mapped[int | None] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int | None] = mapped_column(BigInteger)
    # The queue it's playing and its place there (Humpback's own players), to carry on elsewhere.
    queue_id: Mapped[int | None] = mapped_column(BigInteger)
    item_id: Mapped[int | None] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(String(12))  # playing | paused | buffering | stopped
    position_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger)
    reported_at: Mapped[dt.datetime]
    streams: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    client: Mapped[str | None] = mapped_column(Text)
    subsonic: Mapped[bool] = mapped_column(default=False, server_default="false")
    address: Mapped[str | None] = mapped_column(String(64))
    network: Mapped[str | None] = mapped_column(String(8))  # lan | wan
    location: Mapped[str | None] = mapped_column(Text)
    country_code: Mapped[str | None] = mapped_column(String(2))
    volume: Mapped[float | None] = mapped_column(Float)
    muted: Mapped[bool | None]
    can_start: Mapped[bool | None]
    queue_version: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str | None] = mapped_column(String(8))
    line_seen_at: Mapped[dt.datetime | None]
    fades: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class PlayerCommand(Base):
    """What one of a person's players is told to do by another of theirs, or by a script with
    a token (humpback.player.commands): its `command` and what goes with it (`args`, such as
    a seek's place). `by`: the player that asked, and what it is (`by_client`, as NowPlaying's
    `client`). `take_over`: a pause because `by` carried on from it, which a stop follows once
    `by` plays (`followed_at`). `done_at`: when the player said it had done it, and `failed`
    why it couldn't (such as "needs a click"). Kept a day."""

    __tablename__ = "player_commands"
    __table_args__ = (
        Index("ix_player_commands_player", "user_id", "player"),
        Index("ix_player_commands_by", "user_id", "by_player"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    player: Mapped[str] = mapped_column(String(80))
    command: Mapped[str] = mapped_column(String(16))  # humpback.player.commands.Command
    args: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    by_player: Mapped[str | None] = mapped_column(String(80))
    by_client: Mapped[str | None] = mapped_column(Text)
    take_over: Mapped[bool] = mapped_column(default=False, server_default="false")
    made_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    done_at: Mapped[dt.datetime | None]
    followed_at: Mapped[dt.datetime | None]
    failed: Mapped[str | None] = mapped_column(String(40))


class Backup(Base):
    """A backup of the server (humpback.backup): one to download, or in a music folder
    (`folder`, as the worker sees it). `covers`: with the large covers the music files hold.
    `sonic`: with the sonic analysis's results. `scheduled`: made by the schedule, which keeps
    the last few. While it's made: its `step` (database, files, sonic or check), and how far
    that is (bytes)."""

    __tablename__ = "backups"

    id: Mapped[int] = mapped_column(primary_key=True)
    folder: Mapped[str | None] = mapped_column(Text)
    covers: Mapped[bool] = mapped_column(default=True, server_default="true")
    sonic: Mapped[bool] = mapped_column(default=False, server_default="false")
    scheduled: Mapped[bool] = mapped_column(default=False, server_default="false")
    # queued | running | done | failed | deleting
    status: Mapped[str] = mapped_column(String(16), default="queued")
    step: Mapped[str | None] = mapped_column(String(16))
    done: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    total: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    size: Mapped[int | None] = mapped_column(BigInteger)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    started_at: Mapped[dt.datetime | None]
    finished_at: Mapped[dt.datetime | None]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
