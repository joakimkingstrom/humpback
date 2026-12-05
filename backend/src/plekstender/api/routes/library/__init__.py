"""Browse the mirrored library, and an image proxy for Plex artwork.

Every query joins the current user's `user_item_state` rows, so people only see items
their own Plex account can access, in the music libraries they selected.
"""

# One router for all of it (`base.router`), which each module below adds its routes to as
# it's imported: artists, albums, tags, search, a track's versions, collections, pictures.
# The order matters where two addresses could be taken for each other
# (/library/albums/index and /library/albums/{rating_key}): such routes are in one module,
# in the order they're matched.
from plekstender.api.routes.library import (  # noqa: F401  (for their routes)
    albums,
    artists,
    collections,
    images,
    search,
    tags,
    versions,
)
from plekstender.api.routes.library.base import photos_router, router
from plekstender.library.queries import VARIOUS, like_pattern, plays_of, visible

# (The names these had when this was one module, for the Tracks listing, which another
# change is being made to: it'll take them from `library.queries` once that's in.)
_VARIOUS = VARIOUS
_like = like_pattern

__all__ = ["photos_router", "plays_of", "router", "visible"]
