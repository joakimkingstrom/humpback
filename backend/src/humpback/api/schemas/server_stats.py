"""Server stats, for admins (humpback.server_stats)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

__all__ = [
    "PlayingNowOut",
    "PublicLinkPlayingOut",
    "ServerHistoryOut",
    "ServerPartOut",
    "ServerStatsOut",
    "StreamCountOut",
    "TailscaleStatsOut",
    "TopListenerOut",
    "TrackQualityOut",
]


class TrackQualityOut(BaseModel):
    original: bool = Field(description="Sent as the file is.")
    text: str = Field(description='What was sent: "FLAC 24-bit/96 kHz", "AAC 256 kbps".')
    source: str | None = Field(default=None, description="The file it was converted from.")
    kbps: int | None = Field(default=None, description="About how many kbit a second it takes.")


class PlayingNowOut(BaseModel):
    user_id: int
    username: str
    thumb_url: str | None
    player: str
    library_id: int
    item_key: int
    title: str
    artist: str | None
    album: str | None
    year: int | None
    thumb: str | None = Field(description="The cover, as the library's pictures are asked for.")
    state: Literal["playing", "paused", "buffering"]
    position_ms: int
    duration_ms: int | None
    quality: TrackQualityOut | None = Field(description="None: not known (nothing was sent).")
    client: str | None = Field(description='The player: "Safari · macOS", an app\'s name.')
    subsonic: bool
    address: str | None
    network: Literal["lan", "wan"] | None
    location: str | None
    country_code: str | None


class PublicLinkPlayingOut(BaseModel):
    id: int
    kind: str = Field(description="album | song | tape | cd | soniverse")
    title: str
    subtitle: str | None
    maker_id: int
    maker: str
    maker_thumb_url: str | None
    listening: int = Field(description="Listeners who started a track in the last 10 minutes.")
    countries: list[str] = Field(description="Their countries (ISO codes), from their addresses.")
    quality: str = Field(description="The most a link sends: original, cd or a bitrate.")
    sent_today: int = Field(description="Bytes sent today.")
    bandwidth_mb: int | None = Field(
        description="What a link may send in a day (MB); None: no limit."
    )
    plays: int


class ServerPartOut(BaseModel):
    """One of Humpback's containers, or Cloudflare, as it last reported (in the last few
    minutes); None where it isn't measured."""

    part: str
    cpu: float | None = Field(default=None, description="Percent of the whole machine.")
    memory: int | None = Field(default=None, description="Bytes in use.")
    typical_ms: float | None = Field(default=None, description="The median answer's time.")
    slow_ms: float | None = Field(default=None, description="The 95th percentile's.")
    requests: int | None = Field(default=None, description="Cloudflare: in the last hour.")
    note: str | None = Field(
        default=None,
        description="The analyser: tracks left. Cloudflare: the data centre's code.",
    )
    connections: int | None = Field(
        default=None, description="The database's in use; cloudflared: its tunnel's."
    )
    busy_minutes: int | None = Field(
        default=None,
        description="The web app: minutes in the last hour when something waited for it over "
        "half a second (its event loop or its threads). None: not measured.",
    )
    busy_from: int | None = Field(
        default=None, description="The web app: from this many busy minutes, admins are told."
    )
    connections_max: int | None = None
    files_open: int | None = Field(default=None, description="The media service's, now.")
    tunnel: bool | None = Field(
        default=None, description="Cloudflare: its tunnel connected (None: not known)."
    )
    through_today: int | None = Field(
        default=None,
        description="Cloudflare: bytes through its tunnel since midnight, both ways (None: "
        "cloudflared doesn't count them, or hasn't for long enough).",
    )


class TailscaleStatsOut(BaseModel):
    state: str = Field(description="Running, NeedsLogin, Stopped, …")
    online: int = Field(description="The tailnet's other devices online now.")
    devices: int = Field(description="The tailnet's other devices.")
    relay: str | None = Field(description="The nearest relay's region code (DERP).")
    funnel: bool
    sent: int = Field(description="Bytes sent to the other devices since Tailscale started.")
    sent_today: int | None = Field(
        default=None, description="Of those, today's (None: not counted yet today)."
    )


class ServerStatsOut(BaseModel):
    playing: list[PlayingNowOut]
    links: list[PublicLinkPlayingOut]
    cores: int
    cpu: float | None = Field(description="The whole machine's, percent (the last minute).")
    memory: int | None = Field(description="The whole machine's in use (bytes).")
    memory_total: int | None
    streams: int = Field(description="Playing now: people's players and links' listeners.")
    kbps: int = Field(description="About what the streams playing now take.")
    sent_today: int = Field(description="Audio sent today (bytes).")
    parts: list[ServerPartOut]
    tailscale: TailscaleStatsOut | None = Field(description="None: not in use.")


class ServerHistoryOut(BaseModel):
    """The span asked for, the oldest point first; None where nothing was measured."""

    at: list[str] = Field(description="Each point's start (ISO).")
    cpu: list[float | None]
    memory: list[int | None]
    memory_total: int | None
    mbps: list[float | None] = Field(description="Audio sent, Mbit/s on average.")


class TopListenerOut(BaseModel):
    user_id: int
    username: str
    thumb_url: str | None
    scrobbles: int
    hours: float
    sent: int = Field(description="Audio sent (bytes).")
    top_artist: str | None
    top_artist_share: float | None = Field(
        default=None, description="Of their scrobbles, how many were their top artist's (0 to 1)."
    )


class StreamCountOut(BaseModel):
    streams: int
    others: int = Field(
        description="Those not on the asking admin's own players: links' listeners included."
    )
