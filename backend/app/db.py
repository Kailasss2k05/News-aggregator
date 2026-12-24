"""MongoDB connection, collections and a small circuit breaker.

The client connects lazily, so the app still starts if Mongo is down.

Circuit breaker: when a Mongo call fails we remember it for RETRY_AFTER
seconds and skip Mongo entirely during that window. Without this, every
request would wait for the 2-second server-selection timeout again.
"""
import logging
import time

from pymongo import MongoClient

from app import config

log = logging.getLogger(__name__)

# Short timeout so a missing Mongo fails fast instead of hanging a request.
# tz_aware=True makes Mongo return timezone-aware datetimes (UTC).
client = MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=2000, tz_aware=True)
db = client[config.MONGODB_DB]

# Each collection uses a meaningful _id (user id, category, article id),
# and _id is always indexed, so no extra indexes are needed.
users = db["users"]                    # { _id: user_id, bookmarks: [...], history: [...] }
articles_cache = db["articles_cache"]  # { _id: category, articles: [...], fetched_at }
summaries = db["summaries"]            # { _id: article_id, bullets: [...], engine, created_at }

RETRY_AFTER = 30  # seconds to skip Mongo after a failure
_down_until = 0.0


def available() -> bool:
    """False while the breaker is open (Mongo failed recently)."""
    return time.monotonic() >= _down_until


def mark_down() -> None:
    """Open the breaker: skip Mongo for the next RETRY_AFTER seconds."""
    global _down_until
    if available():
        log.warning("MongoDB unreachable; using the local fallback for %ss", RETRY_AFTER)
    _down_until = time.monotonic() + RETRY_AFTER


def mark_up() -> None:
    global _down_until
    _down_until = 0.0


def mongo_ok() -> bool:
    """True if MongoDB answers a ping. Answers instantly while the breaker is open."""
    if not available():
        return False
    try:
        client.admin.command("ping")
        return True
    except Exception:
        mark_down()
        return False
