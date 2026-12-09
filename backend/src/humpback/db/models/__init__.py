"""Database models (SQLAlchemy 2.0, typed declarative)."""

# One module per area; everything is here too, so `from plekstender.db.models import X` works
# wherever X lives, and importing this registers every table on `Base.metadata`.
from plekstender.db.models.accounts import *  # noqa: F403
from plekstender.db.models.artwork import *  # noqa: F403
from plekstender.db.models.base import *  # noqa: F403
from plekstender.db.models.discover import *  # noqa: F403
from plekstender.db.models.files import *  # noqa: F403
from plekstender.db.models.gigs import *  # noqa: F403
from plekstender.db.models.library import *  # noqa: F403
from plekstender.db.models.listening import *  # noqa: F403
from plekstender.db.models.live import *  # noqa: F403
from plekstender.db.models.news import *  # noqa: F403
from plekstender.db.models.player import *  # noqa: F403
from plekstender.db.models.playlists import *  # noqa: F403
from plekstender.db.models.sharing import *  # noqa: F403
