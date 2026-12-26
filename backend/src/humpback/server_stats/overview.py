"""Server stats, read for the page: what's playing now and how it's sent, the public links being
played, the machine and Humpback's containers (as they last reported: humpback.server_stats.
counting), up to the last seven days, and the top listeners."""

from __future__ import annotations

import datetime as dt
import itertools
import logging
from typing import Any, Literal

from sqlalchemy import and_, distinct, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sharing, tailscale
from humpback.api.schemas import (
    PlayingNowOut,
    PublicLinkPlayingOut,
    ServerHistoryOut,
    ServerPartOut,
    ServerStatsOut,
    TailscaleStatsOut,
    TopListenerOut,
    TrackQualityOut,
)
from humpback.config import Settings
from humpback.db.models import (
    Album,
    Artist,
    Listen,
    MediaFile,
    ServerSample,
    ShareLink,
    SharePlayStart,
    ShareVisitor,
    StreamUse,
    Track,
    User,
)
from humpback.db.models.base import utcnow
from humpback.server_stats import busy, machine
from humpback.server_stats.playing import live, position

log = logging.getLogger(__name__)

LISTENING_FOR = dt.timedelta(minutes=10)  # a link's listener: started a track this lately
FRESH = dt.timedelta(minutes=3)  # a part's last report, if it's still running
Span = Literal["5m", "1h", "8h", "24h", "7d"]
# Each span's step between points, and its points (the samples are written each minute).
SPANS: dict[str, tuple[dt.timedelta, int]] = {
    "5m": (dt.timedelta(minutes=1), 5),
    "1h": (dt.timedelta(minutes=1), 60),
    "8h": (dt.timedelta(minutes=5), 96),
    "24h": (dt.timedelta(minutes=5), 288),
    "7d": (dt.timedelta(hours=1), 168),
}
# What a stream takes when nothing better is known (kbit a second): CD quality's FLAC.
LOSSLESS_KBPS = 900

Period = Literal["today", "7", "30", "all"]

_NAMES = {
    "flac": "FLAC", "alac": "ALAC", "mp3": "MP3", "aac": "AAC", "vorbis": "Ogg Vorbis",
    "opus": "Opus", "pcm": "PCM", "wavpack": "WavPack", "ape": "APE", "dsd": "DSD",
    "wma": "WMA", "tta": "TTA", "musepack": "Musepack",
}  # fmt: skip


def _khz(rate: int) -> str:
    return f"{rate / 1000:g}"


def file_text(audio: dict[str, Any] | None, file_format: str | None) -> str | None:
    """How a file's sound is stored: "FLAC 24-bit/96 kHz", "MP3 320 kbps"."""
    audio = audio or {}
    codec = str(audio.get("codec") or file_format or "").lower()
    if not codec:
        return None
    name = _NAMES.get(codec, codec.upper())
    bits, rate, kbps = audio.get("bits"), audio.get("sample_rate"), audio.get("bitrate")
    if bits and rate:
        return f"{name} {bits}-bit/{_khz(rate)} kHz"
    if kbps:
        return f"{name} {kbps} kbps"
    return name


def _file_kbps(audio: dict[str, Any] | None, track: Track) -> int | None:
    kbps = (audio or {}).get("bitrate")
    if isinstance(kbps, int | float) and kbps > 0:
        return int(kbps)
    if track.file_size and track.duration_ms:
        return int(track.file_size * 8 / track.duration_ms)
    return None


def quality(target: str | None, audio: dict[str, Any] | None, track: Track) -> TrackQualityOut:
    """What a track was sent as: the file (`target` None), or what it was converted to."""
    source = file_text(audio, track.file_format)
    kbps = _file_kbps(audio, track)
    if target is None:
        return TrackQualityOut(original=True, text=source or "The original file", kbps=kbps)
    audio = audio or {}
    if target.startswith("aac"):
        n = int(target.removeprefix("aac"))
        return TrackQualityOut(original=False, text=f"AAC {n} kbps", source=source, kbps=n)
    if target in ("cd44", "cd48"):
        rate = 44100 if target == "cd44" else 48000
        bits, its_rate = audio.get("bits"), audio.get("sample_rate")
        guess = LOSSLESS_KBPS
        if kbps and bits and its_rate:
            guess = round(kbps * 16 * rate / (bits * its_rate))
        return TrackQualityOut(
            original=False,
            text=f"CD quality (FLAC 16-bit/{_khz(rate)} kHz)",
            source=source,
            kbps=guess,
        )
    if target == "hd88":
        return TrackQualityOut(
            original=False, text="FLAC 24-bit/88.2 kHz", source=source, kbps=LOSSLESS_KBPS * 2
        )
    # (FLAC as it was: a lossless file the browser can't play as it is.)
    bits, its_rate = audio.get("bits"), audio.get("sample_rate")
    flac = f"FLAC {bits}-bit/{_khz(its_rate)} kHz" if bits and its_rate else "FLAC"
    return TrackQualityOut(original=False, text=flac, source=source, kbps=kbps)


def _link_kbps(chosen: str) -> int:
    return int(chosen) if chosen.isdigit() else LOSSLESS_KBPS


async def playing_now(db: AsyncSession) -> list[PlayingNowOut]:
    rows = [r for r in await live(db) if r.library_id is not None and r.item_key is not None]
    if not rows:
        return []
    keys = {(r.library_id, r.item_key) for r in rows}
    found = await db.execute(
        select(Track, Album, Artist.title)
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
        .outerjoin(
            Artist,
            and_(Artist.library_id == Track.library_id, Artist.item_key == Track.artist_item_key),
        )
        .where(func.row(Track.library_id, Track.item_key).in_([func.row(*k) for k in keys]))
    )
    tracks = {(t.library_id, t.item_key): (t, album, artist) for t, album, artist in found.all()}
    sounds: dict[tuple[int, int], dict[str, Any] | None] = {}
    for library_id, item_key, audio in await db.execute(
        select(MediaFile.library_id, MediaFile.item_key, MediaFile.audio).where(
            func.row(MediaFile.library_id, MediaFile.item_key).in_([func.row(*k) for k in keys])
        )
    ):
        sounds.setdefault((library_id, item_key), audio)
    users = {
        u.id: u
        for u in await db.scalars(select(User).where(User.id.in_({r.user_id for r in rows})))
    }
    now = utcnow()
    out: list[PlayingNowOut] = []
    for row in rows:
        key = (row.library_id, row.item_key)
        if key not in tracks or row.user_id not in users:
            continue
        track, album, artist = tracks[key]
        user = users[row.user_id]
        sent = str(row.item_key) in row.streams
        out.append(
            PlayingNowOut(
                user_id=user.id,
                username=user.username,
                thumb_url=user.thumb_url,
                player=row.player,
                library_id=track.library_id,
                item_key=track.item_key,
                title=track.title,
                artist=track.original_title or artist,
                album=album.title if album else None,
                year=album.year if album else None,
                thumb=(album.thumb if album else None) or track.thumb,
                state="paused"
                if row.state == "paused"
                else "buffering"
                if row.state == "buffering"
                else "playing",
                position_ms=position(row, now),
                duration_ms=row.duration_ms or track.duration_ms,
                quality=quality(row.streams[str(row.item_key)], sounds.get(key), track)
                if sent
                else None,
                client=row.client,
                subsonic=row.subsonic,
                address=row.address,
                network=row.network if row.network in ("lan", "wan") else None,
                location=row.location,
                country_code=row.country_code,
            )
        )
    return out


async def links_playing(db: AsyncSession) -> list[PublicLinkPlayingOut]:
    since = utcnow() - LISTENING_FOR
    counts = dict(
        (
            await db.execute(
                select(SharePlayStart.link_id, func.count(distinct(SharePlayStart.visitor)))
                .where(SharePlayStart.started_at >= since)
                .group_by(SharePlayStart.link_id)
            )
        ).all()
    )
    if not counts:
        return []
    countries: dict[int, set[str]] = {}
    for link_id, code in await db.execute(
        select(ShareVisitor.link_id, ShareVisitor.country_code)
        .join(
            SharePlayStart,
            and_(
                SharePlayStart.link_id == ShareVisitor.link_id,
                SharePlayStart.visitor == ShareVisitor.visitor,
            ),
        )
        .where(SharePlayStart.started_at >= since, ShareVisitor.country_code.is_not(None))
    ):
        if code:
            countries.setdefault(link_id, set()).add(code)
    limits = await sharing.get_settings(db)
    today = dt.datetime.now(dt.UTC).date()
    out: list[PublicLinkPlayingOut] = []
    for link, user in await db.execute(
        select(ShareLink, User)
        .join(User, User.id == ShareLink.user_id)
        .where(ShareLink.id.in_(list(counts)))
        .order_by(ShareLink.id)
    ):
        out.append(
            PublicLinkPlayingOut(
                id=link.id,
                kind=link.kind,
                title=link.title,
                subtitle=link.subtitle,
                maker_id=user.id,
                maker=user.username,
                maker_thumb_url=user.thumb_url,
                listening=int(counts[link.id]),
                countries=sorted(countries.get(link.id, ())),
                quality=limits.quality,
                sent_today=link.bytes_today if link.bytes_day == today else 0,
                bandwidth_mb=limits.bandwidth_mb,
                plays=link.plays,
            )
        )
    return out


async def total_since(db: AsyncSession, part: str, since: dt.datetime) -> int | None:
    """What Tailscale has sent, or what has gone through cloudflared's tunnel (`part`), since
    `since`: from the running totals the web app writes each minute (each the bytes since it
    started: one lower than the last means it started again, and counts from nothing)."""
    found = (
        await db.scalars(
            select(ServerSample.total)
            .where(
                ServerSample.part == part,
                ServerSample.at >= since - dt.timedelta(minutes=10),
                ServerSample.total.is_not(None),
            )
            .order_by(ServerSample.at)
        )
    ).all()
    totals = [t for t in found if t is not None]
    if len(totals) < 2:
        return None
    sent = 0
    for before, after in itertools.pairwise(totals):
        sent += after - before if after >= before else after
    return sent


async def _tailscale(settings: Settings, db: AsyncSession) -> TailscaleStatsOut | None:
    """Tailscale as it says it is (None: its container isn't there)."""
    if not tailscale.available(settings):
        return None
    try:
        data = await tailscale.raw_status(settings)
    except tailscale.TailscaleError:
        return TailscaleStatsOut(
            state="Unreachable", online=0, devices=0, relay=None, funnel=False, sent=0
        )
    peers = list((data.get("Peer") or {}).values())
    me = data.get("Self") or {}
    return TailscaleStatsOut(
        state=str(data.get("BackendState") or "Unknown"),
        online=sum(1 for p in peers if p.get("Online")),
        devices=len(peers),
        relay=str(me.get("Relay") or "") or None,
        funnel=tailscale.read_serve(settings)[1],
        sent=sum(int(p.get("TxBytes") or 0) for p in peers),
        sent_today=await total_since(db, "tailscale", _local_midnight()),
    )


def _local_midnight() -> dt.datetime:
    now = dt.datetime.now().astimezone()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


async def stats(db: AsyncSession, settings: Settings) -> ServerStatsOut:
    now = utcnow()
    playing = await playing_now(db)
    links = await links_playing(db)
    latest: dict[str, ServerSample] = {}
    for sample in await db.scalars(
        select(ServerSample).where(ServerSample.at >= now - FRESH).order_by(ServerSample.at)
    ):
        latest[sample.part] = sample  # (the newest last)
    machine_row = latest.get("machine")
    parts: list[ServerPartOut] = []
    for name in ("web", "worker", "analyser"):
        if (s := latest.get(name)) is not None:
            parts.append(ServerPartOut(part=name, cpu=s.cpu, memory=s.memory, note=s.note))
    if parts and parts[0].part == "web":
        busy_minutes, measured = await busy.minutes(db, now - busy.HOUR)
        if measured:
            parts[0].busy_minutes, parts[0].busy_from = busy_minutes, busy.BUSY_MINUTES
    used = await db.scalar(
        text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
    )
    most = await db.scalar(text("SHOW max_connections"))
    db_row = latest.get("database")
    parts.append(
        ServerPartOut(
            part="database",
            typical_ms=db_row.typical_ms if db_row else None,
            slow_ms=db_row.slow_ms if db_row else None,
            connections=int(used or 0),
            connections_max=int(most) if most else None,
        )
    )
    media = latest.get("media")
    parts.append(
        ServerPartOut(
            part="media",
            typical_ms=media.typical_ms if media else None,
            slow_ms=media.slow_ms if media else None,
            files_open=media.open if media else None,
        )
    )
    cloudflare = (
        await db.execute(
            select(func.sum(ServerSample.requests), func.max(ServerSample.note)).where(
                ServerSample.part == "cloudflare", ServerSample.at >= now - dt.timedelta(hours=1)
            )
        )
    ).one()
    tunnel = latest.get("cloudflared")
    if cloudflare[0] or tunnel is not None:
        parts.append(
            ServerPartOut(
                part="cloudflare",
                requests=int(cloudflare[0] or 0),
                note=cloudflare[1],
                tunnel=bool(tunnel.connections) if tunnel is not None else None,
                connections=tunnel.connections if tunnel is not None else None,
                through_today=await total_since(db, "cloudflared", _local_midnight()),
            )
        )
    sent_today = await db.scalar(
        select(func.coalesce(func.sum(ServerSample.sent), 0)).where(
            ServerSample.at >= _local_midnight()
        )
    )
    active = [p for p in playing if p.state != "paused"]
    kbps = sum(p.quality.kbps or 0 for p in active if p.quality) + sum(
        link.listening * _link_kbps(link.quality) for link in links
    )
    return ServerStatsOut(
        playing=playing,
        links=links,
        cores=machine.cores(),
        cpu=machine_row.cpu if machine_row else None,
        memory=machine_row.memory if machine_row else None,
        memory_total=machine_row.memory_total if machine_row else None,
        streams=len(active) + sum(link.listening for link in links),
        kbps=kbps,
        sent_today=int(sent_today or 0),
        parts=parts,
        tailscale=await _tailscale(settings, db),
    )


async def stream_count(db: AsyncSession, user_id: int | None = None) -> tuple[int, int]:
    """What's playing now: people's players and links' listeners (for the header's icon). Also
    how many of them aren't `user_id`'s own players."""
    playing = [r for r in await live(db) if r.state != "paused"]
    listeners = int(
        await db.scalar(
            select(
                func.count(distinct(func.row(SharePlayStart.link_id, SharePlayStart.visitor)))
            ).where(SharePlayStart.started_at >= utcnow() - LISTENING_FOR)
        )
        or 0
    )
    others = sum(1 for r in playing if r.user_id != user_id)
    return len(playing) + listeners, others + listeners


async def history(
    db: AsyncSession, span: Span = "24h", now: dt.datetime | None = None
) -> ServerHistoryOut:
    """The span up to now: from a minute a point (five minutes, an hour) to an hour a point
    (seven days)."""
    step, count = SPANS[span]
    now = now or utcnow()
    origin = dt.datetime(2000, 1, 1, tzinfo=dt.UTC)
    end = origin + (now - origin) // step * step
    start = end - step * (count - 1)
    seconds = int(step.total_seconds())
    bucket = func.date_bin(text(f"interval '{seconds} seconds'"), ServerSample.at, origin)
    machine_rows = {
        at: (cpu, memory, total)
        for at, cpu, memory, total in await db.execute(
            select(
                bucket,
                func.avg(ServerSample.cpu),
                func.avg(ServerSample.memory),
                func.max(ServerSample.memory_total),
            )
            .where(ServerSample.part == "machine", ServerSample.at >= start)
            .group_by(bucket)
        )
    }
    sent_rows: dict[dt.datetime, int] = dict(
        (
            await db.execute(
                select(bucket, func.sum(ServerSample.sent))
                .where(ServerSample.at >= start, ServerSample.sent > 0)
                .group_by(bucket)
            )
        ).all()
    )
    points = [start + step * i for i in range(count)]
    seen = set(machine_rows) | set(sent_rows)
    total = max((t for _, _, t in machine_rows.values() if t), default=None)

    def of(at: dt.datetime, i: int) -> Any:
        found = machine_rows.get(at)
        return found[i] if found is not None else None

    return ServerHistoryOut(
        at=[p.isoformat() for p in points],
        cpu=[round(float(v), 1) if (v := of(p, 0)) is not None else None for p in points],
        memory=[int(v) if (v := of(p, 1)) is not None else None for p in points],
        memory_total=int(total) if total else None,
        mbps=[
            round(int(sent_rows.get(p) or 0) * 8 / seconds / 1e6, 2) if p in seen else None
            for p in points
        ],
    )


async def top(db: AsyncSession, period: Period) -> list[TopListenerOut]:
    """Each person who listened in the period: scrobbles, hours, audio sent, their most
    played artist and how many of their scrobbles were that artist's; the most scrobbles
    first."""
    since: dt.datetime | None = {
        "today": _local_midnight(),
        "7": utcnow() - dt.timedelta(days=7),
        "30": utcnow() - dt.timedelta(days=30),
        "all": None,
    }[period]
    heard = select(
        Listen.user_id,
        func.count(),
        func.coalesce(func.sum(Listen.duration_ms), 0),
        func.mode().within_group(Listen.artist_name),
    ).where(Listen.duplicate_of.is_(None))
    used = select(StreamUse.user_id, func.sum(StreamUse.bytes))
    by_artist = (
        select(Listen.user_id, func.count().label("n"))
        .where(Listen.duplicate_of.is_(None), Listen.artist_name.is_not(None))
        .group_by(Listen.user_id, Listen.artist_name)
    )
    if since is not None:
        heard = heard.where(Listen.listened_at >= since)
        used = used.where(StreamUse.day >= since.date())
        by_artist = by_artist.where(Listen.listened_at >= since)
    one = by_artist.subquery()
    most_one = {
        user_id: int(n)
        for user_id, n in await db.execute(
            select(one.c.user_id, func.max(one.c.n)).group_by(one.c.user_id)
        )
    }
    listens = {
        user_id: (int(n), int(ms), artist)
        for user_id, n, ms, artist in await db.execute(heard.group_by(Listen.user_id))
    }
    sent = {
        user_id: int(size or 0)
        for user_id, size in await db.execute(used.group_by(StreamUse.user_id))
    }
    ids = set(listens) | set(sent)
    if not ids:
        return []
    users = {u.id: u for u in await db.scalars(select(User).where(User.id.in_(ids)))}
    out = [
        TopListenerOut(
            user_id=uid,
            username=users[uid].username,
            thumb_url=users[uid].thumb_url,
            scrobbles=listens.get(uid, (0, 0, None))[0],
            hours=round(listens.get(uid, (0, 0, None))[1] / 3_600_000, 1),
            sent=sent.get(uid, 0),
            top_artist=listens.get(uid, (0, 0, None))[2],
            top_artist_share=(
                round(most_one.get(uid, 0) / listens[uid][0], 3)
                if listens.get(uid, (0,))[0]
                else None
            ),
        )
        for uid in ids
        if uid in users
    ]
    return sorted(out, key=lambda t: (-t.scrobbles, -t.sent, t.username.lower()))
