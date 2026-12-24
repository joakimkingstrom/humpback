"""Music news (humpback.news): the stories, the instance's feeds (admins: Settings → Services
→ News, with news switched on or off), people's own feeds, and the stories' pictures (served
through the app: the page may only show its own, and readers' addresses stay private)."""

from __future__ import annotations

from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import or_, select

from humpback.api.deps import AdminDep, DbDep, HttpDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import (
    NewsAdminOut,
    NewsArtistOut,
    NewsFeedIn,
    NewsFeedOut,
    NewsMineOut,
    NewsOnIn,
    NewsOut,
    NewsSourceOut,
    NewsStoryOut,
    Preferences,
)
from humpback.artwork.fetch import FetchError, fetch
from humpback.db.models import Artist, NewsFeed, NewsItem, UserItemState
from humpback.news import (
    PLUGIN,
    SUGGESTED,
    NewsError,
    artists_in,
    enabled,
    read_feed,
    set_enabled,
)
from humpback.sync.parse import normalise_artist

router = APIRouter(prefix="/api/news", tags=["news"])

MOST_OWN = 20
PICTURE_BYTES = 4 * 1024 * 1024


def _feed_out(f: NewsFeed, stories: int) -> NewsFeedOut:
    return NewsFeedOut(
        id=f.id,
        url=f.url,
        title=f.title,
        suggested=f.suggested,
        enabled=f.enabled,
        fetched_at=f.fetched_at,
        error=f.error,
        stories=stories,
    )


async def _counts(db: DbDep, ids: list[int]) -> dict[int, int]:
    from sqlalchemy import func

    if not ids:
        return {}
    rows = await db.execute(
        select(NewsItem.feed_id, func.count())
        .where(NewsItem.feed_id.in_(ids))
        .group_by(NewsItem.feed_id)
    )
    return {k: n for k, n in rows.all()}


async def _refresh_soon() -> None:
    from humpback.worker import enqueue_news_refresh

    await enqueue_news_refresh()


# --- the stories ---------------------------------------------------------------------------


@router.get("", response_model=NewsOut)
async def stories(
    db: DbDep,
    user: UserDep,
    library_id: int,
    about: Literal["all", "artists"] = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
) -> NewsOut:
    """The latest stories from the instance's feeds and your own, the ones about artists in
    your library first and marked (`about=artists`: only those)."""
    if not await enabled(db):
        return NewsOut(enabled=False, stories=[])
    conn = await get_connection(db, user, library_id)
    preferences = Preferences.model_validate(user.preferences or {})
    left_out = preferences.news_left_out
    unwanted = {normalise_artist(name) for name in preferences.news_no_artists}
    rows = await db.execute(
        select(NewsItem, NewsFeed.title, NewsFeed.url)
        .join(NewsFeed, NewsFeed.id == NewsItem.feed_id)
        .where(
            NewsFeed.enabled.is_(True),
            or_(NewsFeed.user_id.is_(None), NewsFeed.user_id == user.id),
            NewsFeed.id.not_in(left_out),
        )
        .order_by(NewsItem.published_at.desc())
        .limit(300)
    )
    artists = await db.execute(
        select(Artist.item_key, Artist.title)
        .join(
            UserItemState,
            (UserItemState.user_id == user.id)
            & (UserItemState.library_id == Artist.library_id)
            & (UserItemState.item_key == Artist.item_key),
        )
        .where(
            Artist.library_id == conn.library_id, Artist.section_key.in_(conn.music_section_keys)
        )
    )
    names = {normalise_artist(t): (k, t) for k, t in artists.all() if t}
    out: list[NewsStoryOut] = []
    seen: set[str] = set()
    for item, feed_title, feed_url in rows.all():
        if item.link in seen:  # (the same story from two feeds)
            continue
        seen.add(item.link)
        found = artists_in(item.title, names)
        if about == "artists" and not found:
            continue
        # (About an artist you want no news about: left out of both widgets.)
        if unwanted and any(normalise_artist(name) in unwanted for _, name in found):
            continue
        out.append(
            NewsStoryOut(
                id=item.id,
                title=item.title,
                link=item.link,
                summary=item.summary,
                site=feed_title or httpx.URL(feed_url).host,
                published_at=item.published_at,
                picture=item.image_url is not None,
                artists=[NewsArtistOut(item_key=k, name=n) for k, n in found],
            )
        )
    # Yours first (the newest of them), then the rest (newest first).
    out.sort(key=lambda s: (not s.artists, -s.published_at.timestamp()))
    return NewsOut(enabled=True, stories=out[:limit])


@router.get("/stories/{item_id}/picture")
async def picture(item_id: int, db: DbDep, user: UserDep, http: HttpDep) -> Response:
    """A story's picture, fetched by the server (public addresses only, size capped)."""
    found = await db.execute(
        select(NewsItem.image_url, NewsFeed.user_id)
        .join(NewsFeed, NewsFeed.id == NewsItem.feed_id)
        .where(NewsItem.id == item_id)
    )
    row = found.first()
    if row is None or row[0] is None or (row[1] is not None and row[1] != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    try:
        body, kind = await fetch(http, row[0], max_bytes=PICTURE_BYTES)
    except FetchError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture") from exc
    if not kind.startswith("image/") or "svg" in kind:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    return Response(
        content=body,
        media_type=kind,
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


# --- your own feeds ------------------------------------------------------------------------


@router.get("/sources", response_model=list[NewsSourceOut])
async def sources(db: DbDep, user: UserDep) -> list[NewsSourceOut]:
    """The feeds your news comes from (the server's, then your own), each with whether you've
    left it out (a news widget's cog; kept in `Preferences.news_left_out`)."""
    left_out = set(Preferences.model_validate(user.preferences or {}).news_left_out)
    feeds = await db.scalars(
        select(NewsFeed)
        .where(
            NewsFeed.enabled.is_(True),
            or_(NewsFeed.user_id.is_(None), NewsFeed.user_id == user.id),
        )
        .order_by(NewsFeed.user_id.is_not(None), NewsFeed.id)
    )
    return [
        NewsSourceOut(
            id=f.id,
            name=f.title or httpx.URL(f.url).host,
            yours=f.user_id is not None,
            left_out=f.id in left_out,
        )
        for f in feeds
    ]


@router.get("/mine", response_model=NewsMineOut)
async def mine(db: DbDep, user: UserDep) -> NewsMineOut:
    """Whether news is on, and your own feeds (shown only to you)."""
    feeds = list(
        await db.scalars(select(NewsFeed).where(NewsFeed.user_id == user.id).order_by(NewsFeed.id))
    )
    counts = await _counts(db, [f.id for f in feeds])
    return NewsMineOut(
        enabled=await enabled(db), feeds=[_feed_out(f, counts.get(f.id, 0)) for f in feeds]
    )


@router.post("/feeds", response_model=NewsFeedOut, status_code=status.HTTP_201_CREATED)
async def add_feed(body: NewsFeedIn, db: DbDep, user: UserDep, http: HttpDep) -> NewsFeedOut:
    """Add a feed: your own, or (admins, `everyone`) the instance's. It's read first, to check
    it's a news feed."""
    if body.everyone and not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins choose everyone's feeds")
    if not body.everyone:
        if not await enabled(db):
            raise HTTPException(status.HTTP_409_CONFLICT, "News is off on this server")
        own = await db.scalars(select(NewsFeed.id).where(NewsFeed.user_id == user.id))
        if len(list(own)) >= MOST_OWN:
            raise HTTPException(status.HTTP_409_CONFLICT, f"{MOST_OWN} feeds at most")
    url = body.url.strip()
    try:
        title, _ = await read_feed(http, url)
    except NewsError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    feed = NewsFeed(user_id=None if body.everyone else user.id, url=url, title=title)
    db.add(feed)
    await db.commit()
    await _refresh_soon()
    return _feed_out(feed, 0)


@router.delete("/feeds/{feed_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_feed(feed_id: int, db: DbDep, user: UserDep) -> Response:
    feed = await db.get(NewsFeed, feed_id)
    if feed is not None and feed.url.startswith(PLUGIN):
        feed = None  # (a plugin's: it goes with the plugin, in Plugins)
    mine_ = feed is not None and feed.user_id == user.id
    everyone = feed is not None and feed.user_id is None and user.is_admin
    if feed is None or not (mine_ or everyone):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such feed")
    await db.delete(feed)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- the instance's (admins) --------------------------------------------------------------


async def _admin_out(db: DbDep) -> NewsAdminOut:
    feeds = list(
        await db.scalars(
            select(NewsFeed)
            # (Not the plugins': they're switched on and off in Plugins.)
            .where(NewsFeed.user_id.is_(None), NewsFeed.url.not_like(f"{PLUGIN}%"))
            .order_by(NewsFeed.id)
        )
    )
    counts = await _counts(db, [f.id for f in feeds])
    by_key = {f.suggested: f for f in feeds if f.suggested}
    out: list[NewsFeedOut] = []
    for key, name, url in SUGGESTED:
        f = by_key.get(key)
        out.append(
            _feed_out(f, counts.get(f.id, 0))
            if f
            else NewsFeedOut(
                id=None,
                url=url,
                title=name,
                suggested=key,
                enabled=False,
                fetched_at=None,
                error=None,
                stories=0,
            )
        )
    out += [_feed_out(f, counts.get(f.id, 0)) for f in feeds if not f.suggested]
    return NewsAdminOut(enabled=await enabled(db), feeds=out)


@router.get("/admin", response_model=NewsAdminOut)
async def admin_settings(db: DbDep, _: AdminDep) -> NewsAdminOut:
    """News on or off, and everyone's feeds: the suggested ones (each on or off) and any added."""
    return await _admin_out(db)


@router.put("/admin", response_model=NewsAdminOut)
async def switch_news(body: NewsOnIn, db: DbDep, _: AdminDep) -> NewsAdminOut:
    """Switch news on (the server fetches the feeds from then on) or off."""
    await set_enabled(db, body.enabled)
    await db.commit()
    if body.enabled:
        await _refresh_soon()
    return await _admin_out(db)


@router.put("/admin/suggested/{key}", response_model=NewsAdminOut)
async def switch_suggested(key: str, body: NewsOnIn, db: DbDep, _: AdminDep) -> NewsAdminOut:
    """One of the suggested feeds on or off."""
    known = {k: (name, url) for k, name, url in SUGGESTED}
    if key not in known:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such feed")
    feed = await db.scalar(select(NewsFeed).where(NewsFeed.suggested == key))
    if feed is None:
        name, url = known[key]
        feed = NewsFeed(user_id=None, suggested=key, url=url, title=name, enabled=body.enabled)
        db.add(feed)
    else:
        feed.enabled = body.enabled
    await db.commit()
    if body.enabled:
        await _refresh_soon()
    return await _admin_out(db)
