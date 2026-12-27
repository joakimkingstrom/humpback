"""Database models (SQLAlchemy 2.0, typed declarative)."""

# One module per area; everything is here too, so `from humpback.db.models import X` works
# wherever X lives, and importing this registers every table on `Base.metadata`.
from humpback.db.models.accounts import *  # noqa: F403
from humpback.db.models.artwork import *  # noqa: F403
from humpback.db.models.base import *  # noqa: F403
from humpback.db.models.broadcasts import *  # noqa: F403
from humpback.db.models.discover import *  # noqa: F403
from humpback.db.models.federation import *  # noqa: F403
from humpback.db.models.files import *  # noqa: F403
from humpback.db.models.gigs import *  # noqa: F403
from humpback.db.models.library import *  # noqa: F403
from humpback.db.models.listening import *  # noqa: F403
from humpback.db.models.live import *  # noqa: F403
from humpback.db.models.metadata import *  # noqa: F403
from humpback.db.models.news import *  # noqa: F403
from humpback.db.models.player import *  # noqa: F403
from humpback.db.models.playlists import *  # noqa: F403
from humpback.db.models.plugins import *  # noqa: F403
from humpback.db.models.server import *  # noqa: F403
from humpback.db.models.sharing import *  # noqa: F403
