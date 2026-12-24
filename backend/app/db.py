"""MongoDB connection, collections, and the one function that talks to Mongo.

Two separate questions are answered here:

1. Do we use Mongo at all?  `enabled()` decides ONCE, the first time it is asked
   (at startup). It never changes while the server runs, so a user's data can't
   jump between Mongo and the local file.

2. Is Mongo answering right now?  `call()` runs every Mongo operation. If Mongo
   was unreachable, a circuit breaker makes later calls fail immediately instead
   of each one waiting for the 2-second timeout. Every RETRY_AFTER seconds one
   call is let through as a probe; if it works, everything goes back to normal.
"""
import logging
import threading
import time

from pymongo import MongoClient
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError

from app import config

log = logging.getLogger(__name__)

# Short timeouts so a missing Mongo fails fast instead of hanging a request.
# tz_aware=True makes Mongo return timezone-aware datetimes (UTC).
client = MongoClient(
    config.MONGODB_URI,
    serverSelectionTimeoutMS=2000,
    connectTimeoutMS=2000,
    socketTimeoutMS=5000,
    tz_aware=True,
)
db = client[config.MONGODB_DB]

# Each collection uses a meaningful _id (user id, category, article id),
# and _id is always indexed, so no extra indexes are needed.
users = db["users"]                    # { _id: user_id, bookmarks: [...], history: [...] }
articles_cache = db["articles_cache"]  # { _id: category, articles: [...], fetched_at }
summaries = db["summaries"]            # { _id: article_id, bullets: [...], engine, created_at }


class MongoDown(Exception):
    """Mongo is not in use, or the operation failed."""


# ---------- 1. use Mongo at all? ----------

_enabled: bool | None = None  # None = not decided yet
_enabled_lock = threading.Lock()


def _decide() -> bool:
    if config.STORAGE in ("mongo", "file"):
        return config.STORAGE == "mongo"
    try:  # "auto": use Mongo if it answers now
        client.admin.command("ping")
        return True
    except PyMongoError:
        log.warning("MongoDB not reachable at startup: using the local file until the next restart")
        return False


def enabled() -> bool:
    global _enabled
    with _enabled_lock:
        if _enabled is None:
            _enabled = _decide()
        return _enabled


# ---------- 2. circuit breaker ----------

RETRY_AFTER = 30  # seconds between probes while Mongo is unreachable
_breaker_lock = threading.Lock()
_is_open = False   # open = Mongo is unreachable, fail fast
_next_probe = 0.0  # time.monotonic() when the next call may try again


def _may_try() -> bool:
    """True if this call may contact Mongo. While open, only one call per window may."""
    global _next_probe
    with _breaker_lock:
        if not _is_open:
            return True
        if time.monotonic() < _next_probe:
            return False
        _next_probe = time.monotonic() + RETRY_AFTER  # this call is the probe; the others keep failing fast
        return True


def _set_open(is_open: bool) -> None:
    global _is_open, _next_probe
    with _breaker_lock:
        if is_open and not _is_open:
            log.warning("MongoDB unreachable; failing fast and retrying every %ss", RETRY_AFTER)
        _is_open = is_open
        if is_open:
            _next_probe = time.monotonic() + RETRY_AFTER


def call(operation):
    """Run `operation()` against Mongo. Raises MongoDown if it can't be done."""
    if not enabled():
        raise MongoDown("Mongo is not in use")
    if not _may_try():
        raise MongoDown("Mongo is unreachable")
    try:
        result = operation()
    except ServerSelectionTimeoutError as e:
        # No server found within 2 s. Only this error opens the breaker: it is the slow
        # one, and a bad write or a dropped connection for one user must not affect others.
        _set_open(True)
        raise MongoDown(type(e).__name__) from e
    except PyMongoError as e:
        log.warning("Mongo operation failed: %s", type(e).__name__)
        _set_open(False)
        raise MongoDown(type(e).__name__) from e
    _set_open(False)
    return result


def mongo_ok() -> bool:
    """True if Mongo is in use and answers a ping."""
    try:
        call(lambda: client.admin.command("ping"))
        return True
    except MongoDown:
        return False
