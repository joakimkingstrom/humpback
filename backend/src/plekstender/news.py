"""Music news: stories from news feeds (RSS or Atom), fetched by the server every hour (asking
only for what's changed) and kept two weeks. The instance's feeds are an admin's choice (some
suggested), once an admin has switched news on; anyone can add feeds of their own, shown only
to them. Stories about artists in someone's library are found by their names in the titles.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import email.utils
import html
import logging
import re
from dataclasses import dataclass
from typing import Any
from xml.etree.ElementTree import Element

import httpx
from defusedxml import ElementTree
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.artwork.fetch import FetchError, fetch_feed
from plekstender.db.instance import _get, _put
from plekstender.db.models import NewsFeed, NewsItem
from plekstender.sync.parse import normalise_artist

log = logging.getLogger(__name__)

SETTING = "news"
KEEP = dt.timedelta(days=14)
AT_ONCE = 4
MOST_ITEMS = 100  # a feed's newest, each time

# Suggested feeds (key, name, address): each switched on or off by an admin.
SUGGESTED: list[tuple[str, str, str]] = [
    ("guardian", "The Guardian (Music)", "https://www.theguardian.com/music/rss"),
    ("pitchfork", "Pitchfork", "https://pitchfork.com/feed/feed-news/rss"),
    ("nme", "NME", "https://www.nme.com/news/music/feed"),
    ("stereogum", "Stereogum", "https://www.stereogum.com/feed/"),
    ("consequence", "Consequence", "https://consequence.net/feed/"),
    ("brooklynvegan", "BrooklynVegan", "https://www.brooklynvegan.com/feed/"),
    (
        "rollingstone",
        "Rolling Stone (Music)",
        "https://www.rollingstone.com/music/music-news/feed/",
    ),
]


class NewsError(Exception):
    pass


async def enabled(db: AsyncSession) -> bool:
    return bool((await _get(db, SETTING) or {}).get("enabled"))


async def set_enabled(db: AsyncSession, on: bool) -> None:
    await _put(db, SETTING, {"enabled": on})


# --- reading a feed --------------------------------------------------------------------


@dataclass
class Story:
    guid: str
    title: str
    link: str
    summary: str | None
    image: str | None
    published: dt.datetime


_TAG = re.compile(r"<[^>]+>")
_ATOM = "{http://www.w3.org/2005/Atom}"
_MEDIA = "{http://search.yahoo.com/mrss/}"


def _local(el: Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _text(el: Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _plain(value: str, most: int = 300) -> str:
    text = html.unescape(_TAG.sub(" ", value))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:most] + ("…" if len(text) > most else "")


def _when(value: str) -> dt.datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        found = email.utils.parsedate_to_datetime(value)
    except TypeError, ValueError:
        try:
            found = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return found if found.tzinfo else found.replace(tzinfo=dt.UTC)


def _web(url: str) -> str | None:
    url = url.strip()
    return url if re.match(r"^https?://", url, re.I) else None


def _picture(el: Element) -> str | None:
    """A story's picture: media:content or media:thumbnail, an image enclosure."""
    for child in el.iter():
        name = _local(child)
        if child.tag in (f"{_MEDIA}content", f"{_MEDIA}thumbnail"):
            url = child.get("url") or ""
            kind = child.get("type") or child.get("medium") or "image"
            if url and "image" in kind:
                return _web(url)
        if name == "enclosure" and (child.get("type") or "").startswith("image"):
            return _web(child.get("url") or "")
    return None


def parse(body: bytes) -> tuple[str | None, list[Story]]:
    """A feed's own title and its stories (RSS 2.0 or Atom), newest first."""
    try:
        root = ElementTree.fromstring(body)
    except Exception as exc:  # (defusedxml raises its own kinds too)
        raise NewsError("That address isn't a news feed (RSS or Atom).") from exc
    stories: list[Story] = []
    now = dt.datetime.now(dt.UTC)
    if _local(root) == "rss" or root.find("channel") is not None:
        channel = root.find("channel")
        if channel is None:
            raise NewsError("That address isn't a news feed (RSS or Atom).")
        title = _text(channel.find("title")) or None
        for item in channel.findall("item"):
            link = _web(_text(item.find("link")))
            name = _plain(_text(item.find("title")), 400)
            if not link or not name:
                continue
            stories.append(
                Story(
                    guid=_text(item.find("guid")) or link,
                    title=name,
                    link=link,
                    summary=_plain(_text(item.find("description"))) or None,
                    image=_picture(item),
                    published=_when(_text(item.find("pubDate"))) or now,
                )
            )
    elif _local(root) == "feed":
        title = _text(root.find(f"{_ATOM}title")) or None
        for entry in root.findall(f"{_ATOM}entry"):
            links = entry.findall(f"{_ATOM}link")
            href = next(
                (lk.get("href") for lk in links if (lk.get("rel") or "alternate") == "alternate"),
                None,
            )
            link = _web(href or "")
            name = _plain(_text(entry.find(f"{_ATOM}title")), 400)
            if not link or not name:
                continue
            when = _text(entry.find(f"{_ATOM}published")) or _text(entry.find(f"{_ATOM}updated"))
            summary = _text(entry.find(f"{_ATOM}summary")) or _text(entry.find(f"{_ATOM}content"))
            stories.append(
                Story(
                    guid=_text(entry.find(f"{_ATOM}id")) or link,
                    title=name,
                    link=link,
                    summary=_plain(summary) or None,
                    image=_picture(entry),
                    published=_when(when) or now,
                )
            )
    else:
        raise NewsError("That address isn't a news feed (RSS or Atom).")
    stories.sort(key=lambda s: s.published, reverse=True)
    return title, stories[:MOST_ITEMS]


# --- fetching ------------------------------------------------------------------------------


async def read_feed(http: httpx.AsyncClient, url: str) -> tuple[str | None, list[Story]]:
    """A feed's title and stories, read now (to check an address before it's added)."""
    try:
        body, _, _ = await fetch_feed(http, url)
    except FetchError as exc:
        raise NewsError(str(exc)) from exc
    return parse(body or b"")


async def refresh(db: AsyncSession, http: httpx.AsyncClient) -> int:
    """Fetch every feed that's on (only while news is on), keep their new stories, and let go
    of those two weeks old. Returns how many stories were new."""
    if not await enabled(db):
        return 0
    feeds = list(await db.scalars(select(NewsFeed).where(NewsFeed.enabled.is_(True))))
    sem = asyncio.Semaphore(AT_ONCE)
    now = dt.datetime.now(dt.UTC)

    async def one(feed: NewsFeed) -> tuple[NewsFeed, list[Story] | None, str | None, Any]:
        async with sem:
            try:
                body, etag, modified = await fetch_feed(
                    http, feed.url, etag=feed.etag, modified=feed.last_modified
                )
                if body is None:
                    return feed, None, None, (etag, modified)
                title, stories = parse(body)
                return feed, stories, title, (etag, modified)
            except (FetchError, NewsError) as exc:
                return feed, None, f"!{exc}", (feed.etag, feed.last_modified)

    added = 0
    for feed, stories, title, (etag, modified) in await asyncio.gather(*(one(f) for f in feeds)):
        feed.fetched_at = now
        if title and title.startswith("!"):
            feed.error = title[1:]
            continue
        feed.error = None
        feed.etag, feed.last_modified = etag, modified
        if title and not feed.title:
            feed.title = title
        fresh = [s for s in stories or [] if now - s.published < KEEP]
        if fresh:
            new = await db.scalars(
                insert(NewsItem)
                .values(
                    [
                        {
                            "feed_id": feed.id,
                            "guid": s.guid[:2000],
                            "title": s.title,
                            "link": s.link,
                            "summary": s.summary,
                            "image_url": s.image,
                            "published_at": min(s.published, now),
                            "fetched_at": now,
                        }
                        for s in fresh
                    ]
                )
                .on_conflict_do_nothing(index_elements=[NewsItem.feed_id, NewsItem.guid])
                .returning(NewsItem.id)
            )
            added += len(list(new))
    await db.execute(delete(NewsItem).where(NewsItem.published_at < now - KEEP))
    await db.commit()
    return added


# --- about whom ----------------------------------------------------------------------------

_WORDS = re.compile("[\\w'\u2019&.!+-]+", re.UNICODE)
_PUNCT = ".,!?:;'\u2019\"\u201c\u201d"


def artists_in(
    title: str, names: dict[str, tuple[int, str]], longest: int = 5
) -> list[tuple[int, str]]:
    """The library's artists named in a story's title (whole words, as listens match names;
    single short words left out: "Yes", "X" would be everywhere)."""
    words = _WORDS.findall(title)
    found: dict[int, str] = {}
    for i in range(len(words)):
        for n in range(min(longest, len(words) - i), 0, -1):
            phrase = " ".join(words[i : i + n]).strip(_PUNCT)
            # ("Sea Power's new album": the band's.)
            phrase = re.sub("['\u2019]s$", "", phrase)
            key = normalise_artist(phrase)
            if n == 1 and len(key) < 4:
                continue
            hit = names.get(key)
            if hit and hit[0] not in found:
                found[hit[0]] = hit[1]
                break
    return list(found.items())
