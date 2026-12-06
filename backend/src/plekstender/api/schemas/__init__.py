"""Request/response models for the HTTP API (these also define the frontend's types)."""

# One module per area; everything is here too, so `from plekstender.api.schemas import X`
# works wherever X lives.
from plekstender.api.schemas.accounts import *  # noqa: F403
from plekstender.api.schemas.artwork import *  # noqa: F403
from plekstender.api.schemas.discover import *  # noqa: F403
from plekstender.api.schemas.files import *  # noqa: F403
from plekstender.api.schemas.gigs import *  # noqa: F403
from plekstender.api.schemas.jobs import *  # noqa: F403
from plekstender.api.schemas.library import *  # noqa: F403
from plekstender.api.schemas.library_stats import *  # noqa: F403
from plekstender.api.schemas.lidarr import *  # noqa: F403
from plekstender.api.schemas.listening import *  # noqa: F403
from plekstender.api.schemas.live import *  # noqa: F403
from plekstender.api.schemas.player import *  # noqa: F403
from plekstender.api.schemas.playlists import *  # noqa: F403
from plekstender.api.schemas.ratings import *  # noqa: F403
from plekstender.api.schemas.releases import *  # noqa: F403
from plekstender.api.schemas.settings import *  # noqa: F403
from plekstender.api.schemas.sharing import *  # noqa: F403
from plekstender.api.schemas.sync import *  # noqa: F403
from plekstender.api.schemas.themes import *  # noqa: F403
