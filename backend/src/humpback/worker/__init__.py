"""Background jobs (procrastinate, backed by Postgres) and the helpers that queue them, by area.
Everything is here too, so `from humpback.worker import x` works wherever x lives, and
importing this registers every task with the app (humpback.worker.base)."""

from humpback.worker.backups import *  # noqa: F403
from humpback.worker.base import *  # noqa: F403
from humpback.worker.files import *  # noqa: F403
from humpback.worker.history import *  # noqa: F403
from humpback.worker.housekeeping import *  # noqa: F403
from humpback.worker.library import *  # noqa: F403
from humpback.worker.live import *  # noqa: F403
from humpback.worker.lookups import *  # noqa: F403
from humpback.worker.metadata import *  # noqa: F403
