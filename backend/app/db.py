"""MongoDB connection and collections.

The client connects lazily, so the app still starts if Mongo is down.
Every caller wraps its Mongo calls in try/except and falls back gracefully.
"""
from pymongo import MongoClient

from app import config

# Short timeout so a missing Mongo fails fast instead of hanging a request.
# tz_aware=True makes Mongo return timezone-aware datetimes (UTC).
client = MongoClient(config.MONGODB_URI, serverSelectionTimeoutMS=2000, tz_aware=True)
db = client[config.MONGODB_DB]

# Each collection uses a meaningful _id (user id, category, article id),
# and _id is always indexed, so no extra indexes are needed.
users = db["users"]                    # { _id: user_id, bookmarks: [...], history: [...] }
articles_cache = db["articles_cache"]  # { _id: category, articles: [...], fetched_at }
summaries = db["summaries"]            # { _id: article_id, bullets: [...], engine, created_at }


def mongo_ok() -> bool:
    """True if MongoDB answers a ping."""
    try:
        client.admin.command("ping")
        return True
    except Exception:
        return False
