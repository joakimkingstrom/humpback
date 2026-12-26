"""Notifications: telling people when something they rely on stops working or nears its
limit, before they notice it themselves; and news (level "info") such as new gigs or top-10
changes, raised by those features (live.refresh, history.top_watch).

The worker looks at every connection's status every few minutes (the same view as Home's
Status card): each one that's amber or red is a notification, raised once per problem.
Repeats update it rather than piling up, a worse level makes it unread again, and it's
resolved by itself when the problem goes away. People's own connections (servers, scrobble
services, calendar links) notify them; the instance's (service keys, limits, SearXNG) notify
admins.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.models import Notification, NotificationState, User

LEVELS = {"info": 0, "warning": 1, "error": 2}
# The connection states (Home's Status card) that are problems to tell people about.
PROBLEM_STATES = frozenset({"warning", "error"})
NEW_GIGS = "gigs:new:"  # + user id
DID_YOU_GO = "gigs:went:"  # + user id + ":" + the gig (a Live gig's id)
PAIRING_ENDED = "pairing:ended:"  # + the pairing's id (for admins)
SHARED_OFFER = "shared:offer:"  # + the offer's id (a PeerShare)
# Something that stopped trying by itself, for admins (who look after the library) to fix:
# + what (scan:<folder id or "all">, arrivals, tags).
STUCK = "stuck:"
NEW_MUSIC = "new-music:"  # + the library's id + ":" + when
NEW_IN_LIBRARY = "New in your library"  # its title, + ": 2 albums"


@dataclass(frozen=True)
class Together:
    """A type whose notifications are shown as one when they came close together: what the one
    is called ("{n}": how many there are), and what each one's own title says around the part
    that's its own (left out in the one's list)."""

    title: str
    before: str = ""
    after: str = ""

    def part(self, title: str) -> str:
        return title.removeprefix(self.before).removesuffix(self.after)


# By how their keys start. (Not here: what has a fix or an answer of its own, such as a
# service that isn't working or a library offered.)
TOGETHER = {
    NEW_MUSIC: Together(NEW_IN_LIBRARY, before=f"{NEW_IN_LIBRARY}: "),
    "top:": Together("News from your top 10s"),
    DID_YOU_GO: Together("Did you go to these {n} gigs?", "Did you go to ", "?"),
    "requests:decided:": Together("News of {n} music requests"),
    f"{STUCK}plugin-update:": Together("Updates for {n} plugins", "An update for "),
    f"{STUCK}plugin:": Together("{n} plugins aren't working", "The plugin ", " isn't working"),
    f"{STUCK}scan:": Together("{n} scans failed"),
}
# Close together: each no longer than this after the one before.
CLOSE = dt.timedelta(hours=6)


def together(found: Sequence[Notification]) -> list[tuple[Together | None, list[Notification]]]:
    """Notifications (the newest first) as they're shown: those of one type that came close
    together as one, where its newest is; the rest each alone."""
    out: list[tuple[Together | None, list[Notification]]] = []
    latest: dict[tuple[str, int | None, str], list[Notification]] = {}
    for n in found:
        prefix = next((p for p in TOGETHER if n.key.startswith(p)), None)
        if prefix is None:
            out.append((None, [n]))
            continue
        same = (prefix, n.user_id, n.level)
        group = latest.get(same)
        if group is not None and group[-1].updated_at - n.updated_at <= CLOSE:
            group.append(n)
            continue
        latest[same] = [n]
        out.append((TOGETHER[prefix], latest[same]))
    return out


@dataclass(frozen=True)
class Problem:
    key: str
    user_id: int | None  # None: the instance's, for admins
    level: str  # warning | error (problems) | info (news, such as new gigs)
    title: str
    detail: str | None
    link: str | None
    about: dict[str, Any] | None = None  # what it tells of, for those told as one total


def problem_title(name: str, level: str) -> str:
    return f"{name} isn't working" if level == "error" else f"{name} needs a look"


async def raise_problem(db: AsyncSession, problem: Problem, now: dt.datetime) -> Notification:
    """Raise a problem, or update the notification it already has."""
    found = await db.scalar(select(Notification).where(Notification.key == problem.key))
    if found is None:
        found = Notification(
            key=problem.key,
            user_id=problem.user_id,
            level=problem.level,
            title=problem.title,
            detail=problem.detail,
            link=problem.link,
            about=problem.about,
            first_at=now,
            updated_at=now,
        )
        db.add(found)
        await db.flush()
        return found
    fresh = found.resolved_at is not None
    worse = LEVELS.get(problem.level, 0) > LEVELS.get(found.level, 0)
    changed = (found.level, found.title, found.detail, found.link) != (
        problem.level,
        problem.title,
        problem.detail,
        problem.link,
    )
    if fresh:
        # Back again after being fixed: a new notification as far as anyone's concerned.
        found.first_at = now
        found.resolved_at = None
        found.hidden_at = None
    if fresh or worse:
        await db.execute(
            delete(NotificationState).where(NotificationState.notification_id == found.id)
        )
    if fresh or changed:
        found.level, found.title = problem.level, problem.title
        found.detail, found.link = problem.detail, problem.link
        found.about = problem.about
        found.updated_at = now
    return found


async def resolve_others(db: AsyncSession, prefix: str, active: set[str], now: dt.datetime) -> int:
    """Resolve the open notifications under `prefix` whose problem has gone away."""
    result = await db.execute(
        update(Notification)
        .where(
            Notification.key.startswith(prefix, autoescape=True),
            Notification.resolved_at.is_(None),
            Notification.key.not_in(active) if active else Notification.id.is_not(None),
        )
        .values(resolved_at=now, updated_at=now)
    )
    return result.rowcount or 0  # type: ignore[attr-defined]


async def stuck(
    db: AsyncSession, what: str, title: str, detail: str, link: str, level: str = "error"
) -> None:
    """Something stopped trying by itself: the admins are told what, and what to do. Told
    again (unread) only once it's been fixed and comes back. The caller commits."""
    await raise_problem(
        db,
        Problem(
            key=f"{STUCK}{what}", user_id=None, level=level, title=title, detail=detail, link=link
        ),
        dt.datetime.now(dt.UTC),
    )


async def unstuck(db: AsyncSession, what: str) -> None:
    """What `stuck` told of works again: resolved. `what` ending in ":" resolves all under it.
    The caller commits."""
    key = f"{STUCK}{what}"
    now = dt.datetime.now(dt.UTC)
    await db.execute(
        update(Notification)
        .where(
            Notification.key.startswith(key, autoescape=True)
            if key.endswith(":")
            else Notification.key == key,
            Notification.resolved_at.is_(None),
        )
        .values(resolved_at=now, updated_at=now)
    )


async def check(db: AsyncSession, http: httpx.AsyncClient, settings: Settings) -> int:
    """Raise and resolve notifications from every connection's status. Returns how many
    problems are open."""
    from humpback.api.routes.statuses import instance_connections, your_connections

    now = dt.datetime.now(dt.UTC)
    open_problems = 0
    for user_id in list(await db.scalars(select(User.id))):
        problems = [
            Problem(
                key=f"user:{user_id}:{c.name}",
                user_id=user_id,
                level=c.state,
                title=problem_title(c.name, c.state),
                detail=c.detail,
                link=c.link,
            )
            for c in await your_connections(db, user_id)
            if c.state in PROBLEM_STATES
        ]
        for p in problems:
            await raise_problem(db, p, now)
        await resolve_others(db, f"user:{user_id}:", {p.key for p in problems}, now)
        open_problems += len(problems)
        await ask_did_you_go(db, user_id, now)
    instance = [
        Problem(
            key=f"instance:{c.name}",
            user_id=None,
            level=c.state,
            title=problem_title(c.name, c.state),
            detail=c.detail,
            link=c.link,
        )
        for c in await instance_connections(db, http, settings, admin=True)
        if c.state in PROBLEM_STATES
    ]
    for p in instance:
        await raise_problem(db, p, now)
    await resolve_others(db, "instance:", {p.key for p in instance}, now)
    await db.commit()
    return open_problems + len(instance)


async def ask_did_you_go(db: AsyncSession, user_id: int, now: dt.datetime) -> None:
    """From the day after a starred (or ticketed) gig, in the person's time zone: "Did you
    go to …?", one notification a gig, linking to Gigs → Been to. Gone once it's answered
    (I went, or Didn't go), as Been to asks no more."""
    from humpback.api.routes.gigs import _past_live, user_today

    user = await db.get(User, user_id)
    if user is None:
        return
    prefix = f"{DID_YOU_GO}{user_id}:"
    asked: set[str] = set()
    for group in await _past_live(db, user_id, user_today(user.preferences)):
        show = group[0]
        who = show.name if show.festival or not show.artists else show.artists[0]["name"]
        place = ", ".join(p for p in (show.venue, show.city) if p)
        key = f"{prefix}{min(r.id for r in group)}"
        asked.add(key)
        await raise_problem(
            db,
            Problem(
                key=key,
                user_id=user_id,
                level="info",
                title=f"Did you go to {who}?",
                detail=" · ".join(
                    p for p in (show.start_date.strftime("%a %-d %b %Y"), place) if p
                ),
                link="/gigs/been-to",
            ),
            now,
        )
    await db.execute(
        delete(Notification).where(
            Notification.key.startswith(prefix, autoescape=True),
            Notification.key.not_in(asked) if asked else Notification.id.is_not(None),
        )
    )


async def notify_new_gigs(
    db: AsyncSession, user_id: int, now: dt.datetime, found_more: bool
) -> None:
    """After a gig refresh: one notification for the gigs first found in the past week (what
    Gigs → Upcoming → New lists). It's made when a refresh finds new gigs, kept up to date
    after each refresh, unread again whenever more are found, and gone when none are new."""
    from humpback.api.routes.live import _upcoming  # the gigs Upcoming lists, merged

    new = [g for g in await _upcoming(db, user_id) if g.is_new]
    key = f"{NEW_GIGS}{user_id}"
    found = await db.scalar(select(Notification).where(Notification.key == key))
    if not new:
        if found is not None:
            await db.delete(found)
        return
    if found is None and not found_more:
        return
    names = list(
        dict.fromkeys(
            (g.name if g.festival and g.name else g.artists[0].name if g.artists else g.name) or "?"
            for g in new
        )
    )
    detail = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    note = await raise_problem(
        db,
        Problem(
            key=key,
            user_id=user_id,
            level="info",
            title=f"{len(new)} new {'gig' if len(new) == 1 else 'gigs'}",
            detail=detail,
            link="/gigs?show=new",
        ),
        now,
    )
    if found_more and found is not None:  # more found: new again for them
        note.updated_at = now
        await db.execute(
            delete(NotificationState).where(NotificationState.notification_id == note.id)
        )


async def pairing_ended(db: AsyncSession, peer_id: int, name: str, now: dt.datetime) -> None:
    """A paired server ended the pairing from its side: the admins here are told, rather
    than it just disappearing from Other servers. The caller commits."""
    await raise_problem(
        db,
        Problem(
            key=f"{PAIRING_ENDED}{peer_id}",
            user_id=None,
            level="warning",
            title=f"{name} ended the pairing",
            detail=(
                f"What {name} shared, its libraries and metadata, is no longer here. To pair "
                "again, either server can send a new invite link."
            ),
            link="/settings/common/network/general",
        ),
        now,
    )


async def tell_of_offers(db: AsyncSession, now: dt.datetime) -> None:
    """A notification for each library a paired server offers someone here, once: Add (in the
    bell) takes it, and Ignore puts the notification away, the offer staying in Profile →
    Shared with you to take later. Taken: hidden, and not told again if it's left later. An
    offer that ends: gone, so one made again is told again. The caller commits."""
    from humpback.db.models import Peer, PeerLibrary, PeerShare
    from humpback.own_library import NAME

    offers = {
        f"{SHARED_OFFER}{share.id}": (share, peer, library)
        for share, peer, library in await db.execute(
            select(PeerShare, Peer, PeerLibrary)
            .join(Peer, Peer.id == PeerShare.peer_id)
            .outerjoin(PeerLibrary, PeerLibrary.peer_id == Peer.id)
        )
    }
    told = {
        n.key: n
        for n in await db.scalars(
            select(Notification).where(Notification.key.startswith(SHARED_OFFER, autoescape=True))
        )
    }
    for key, gone in told.items():
        if key not in offers:
            await db.delete(gone)
    for key, (share, peer, library) in offers.items():
        found = told.get(key)
        taken = share.accepted_at is not None
        if found is not None:
            if taken and found.hidden_at is None:
                found.hidden_at = now
            continue
        named = f"{library.name}. " if library is not None and library.name != NAME else ""
        db.add(
            Notification(
                key=key,
                user_id=share.user_id,
                level="info",
                title=f"{peer.name} shares a library with you",
                detail=f"{named}Add it to have its music alongside yours. Or ignore this, and "
                "add it later in Settings → You → Profile.",
                link="/settings/you/profile",
                first_at=now,
                updated_at=now,
                # (Taken already, before there were these: never told.)
                hidden_at=now if taken else None,
            )
        )
    await db.flush()
