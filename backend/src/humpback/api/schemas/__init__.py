"""Request/response models for the HTTP API (these also define the frontend's types)."""

# One module per area; everything is here too, so `from humpback.api.schemas import X`
# works wherever X lives.
from humpback.api.schemas.accounts import *  # noqa: F403
from humpback.api.schemas.artwork import *  # noqa: F403
from humpback.api.schemas.backups import *  # noqa: F403
from humpback.api.schemas.broadcasts import *  # noqa: F403
from humpback.api.schemas.discover import *  # noqa: F403
from humpback.api.schemas.federation import *  # noqa: F403
from humpback.api.schemas.files import *  # noqa: F403
from humpback.api.schemas.gigs import *  # noqa: F403
from humpback.api.schemas.jobs import *  # noqa: F403
from humpback.api.schemas.library import *  # noqa: F403
from humpback.api.schemas.library_stats import *  # noqa: F403
from humpback.api.schemas.lidarr import *  # noqa: F403
from humpback.api.schemas.liner import *  # noqa: F403
from humpback.api.schemas.listening import *  # noqa: F403
from humpback.api.schemas.live import *  # noqa: F403
from humpback.api.schemas.metadata import *  # noqa: F403
from humpback.api.schemas.my_library import *  # noqa: F403
from humpback.api.schemas.player import *  # noqa: F403
from humpback.api.schemas.playlists import *  # noqa: F403
from humpback.api.schemas.plugins import *  # noqa: F403
from humpback.api.schemas.ratings import *  # noqa: F403
from humpback.api.schemas.releases import *  # noqa: F403
from humpback.api.schemas.server_stats import *  # noqa: F403
from humpback.api.schemas.settings import *  # noqa: F403
from humpback.api.schemas.sharing import *  # noqa: F403
from humpback.api.schemas.soniverse import *  # noqa: F403
from humpback.api.schemas.sync import *  # noqa: F403
from humpback.api.schemas.themes import *  # noqa: F403
