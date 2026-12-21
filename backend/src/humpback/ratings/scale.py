"""How each person rates (You → Profile → Ratings): half stars, whole stars, or likes and
dislikes.

Ratings are kept on one scale whichever way someone rates: 0-10, a half star each. A like
saves three, four or five stars (6, 8 or 10, the person's choice, so that moving to stars
later keeps what they liked in the right place), and a dislike one star (2). Read the other
way, anything over two and a half stars is a like, and anything rated at or under it a
dislike.

What reads a rating as loved or disliked asks here, so it follows the person's own way of
rating: someone who likes at three stars still has favourites.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import User

Scale = Literal["half", "whole", "thumbs"]
SCALES: tuple[Scale, ...] = ("half", "whole", "thumbs")
LIKES = (6.0, 8.0, 10.0)
DISLIKE = 2.0  # one star
MIDDLE = 5.0  # two and a half stars: over it a like, at or under it a dislike


@dataclass(frozen=True)
class RatingScale:
    scale: Scale = "half"
    like: float = 6.0

    @property
    def thumbs(self) -> bool:
        return self.scale == "thumbs"

    def lean(self, rating: float | None) -> float:
        """-1 (the lowest rated) ... 1 (the favourites); 0 unrated."""
        if rating is None:
            return 0.0
        if self.thumbs:
            return 1.0 if rating > MIDDLE else -1.0
        return (rating - MIDDLE) / MIDDLE

    def share(self, rating: float) -> float:
        """0 ... 1, as `lean`: with stars, the rating out of ten."""
        return (self.lean(rating) + 1) / 2

    def loved_at(self, stars: float) -> float:
        """The rating from which a song counts as loved, `stars` (0-10) for star ratings:
        for likes, any like."""
        return MIDDLE + 1 if self.thumbs else stars

    def disliked_at(self, stars: float) -> float:
        """The rating up to which a song counts as disliked, as `loved_at`."""
        return MIDDLE if self.thumbs else stars

    @property
    def starred_at(self) -> float:
        """What a star is in apps using Subsonic: five stars, or a like."""
        return MIDDLE + 1 if self.thumbs else 10.0

    @property
    def star(self) -> float:
        """The rating a star from such an app saves."""
        return self.like if self.thumbs else 10.0


def of(preferences: dict[str, Any] | None) -> RatingScale:
    """The person's way of rating, from their preferences (the default where it's unset)."""
    chosen = (preferences or {}).get("ratings") or {}
    scale = chosen.get("scale")
    like = chosen.get("like")
    return RatingScale(
        scale=scale if scale in SCALES else "half",
        like=float(like) if like in LIKES else 6.0,
    )


async def of_user(db: AsyncSession, user_id: int) -> RatingScale:
    return of(await db.scalar(select(User.preferences).where(User.id == user_id)))
