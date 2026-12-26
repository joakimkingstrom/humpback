"""Browse the library, and its pictures.

Every query joins the current user's `user_item_state` rows, so people only see items
they have access to, in the music libraries they selected.
"""

# One router for all of it (`base.router`), which each module below adds its routes to as
# it's imported: artists, albums, a better copy through Lidarr, tags, search, a track's
# versions, heard so far, pictures.
# The order matters where two addresses could be taken for each other
# (/library/albums/index and /library/albums/{item_key}): such routes are in one module,
# in the order they're matched.
from humpback.api.routes.library import (  # noqa: F401  (for their routes)
    albums,
    artists,
    better_copy,
    collections,
    heard,
    images,
    liner,
    search,
    tags,
    versions,
)
from humpback.api.routes.library.base import photos_router, router

__all__ = ["photos_router", "router"]
