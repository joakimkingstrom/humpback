"""Music news feeds and their stories."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from plekstender.db.models.base import Base


class NewsFeed(Base):
    """A music news feed (RSS or Atom): the instance's (an admin's choice, `user_id` None; a
    suggested one by its `suggested` key) or someone's own (shown only to them)."""

    __tablename__ = "news_feeds"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    suggested: Mapped[str | None] = mapped_column(String(32))
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(default=True)
    etag: Mapped[str | None] = mapped_column(Text)
    last_modified: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[dt.datetime | None]
    error: Mapped[str | None] = mapped_column(Text)
    added_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NewsItem(Base):
    """A story from a news feed, kept two weeks."""

    __tablename__ = "news_items"
    __table_args__ = (
        UniqueConstraint("feed_id", "guid"),
        Index("ix_news_items_published", "published_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    feed_id: Mapped[int] = mapped_column(ForeignKey("news_feeds.id", ondelete="CASCADE"))
    guid: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    link: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[dt.datetime]
    fetched_at: Mapped[dt.datetime]
