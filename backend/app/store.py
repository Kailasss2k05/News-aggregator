"""Persistence for users (bookmarks, history) and summaries.

MongoDB is the primary store. When it is unreachable (or the circuit breaker
in db.py is open), the same data goes to a local JSON file instead, so the
app keeps working in a demo or on a laptop without Mongo.

Note: the two stores are independent. Data saved while Mongo was down lives
in the file and is not copied into Mongo later. The file is meant for
development and demos; production should run with Mongo.
"""
import json
import logging
import threading
from datetime import datetime
from pathlib import Path

from pymongo.errors import PyMongoError

from app import config, db

log = logging.getLogger(__name__)

HISTORY_LIMIT = 50
BOOKMARK_LIMIT = 500


class StoreError(Exception):
    """Neither Mongo nor the local file could be used."""


# =====================================================================
# Mongo helper
# =====================================================================

class _Unavailable(Exception):
    pass


def _mongo(op):
    """Run a Mongo operation, or raise _Unavailable if Mongo is down."""
    if not db.available():
        raise _Unavailable
    try:
        return op()
    except PyMongoError as e:
        log.warning("Mongo call failed: %s", type(e).__name__)
        db.mark_down()
        raise _Unavailable


# =====================================================================
# Local JSON file fallback
# =====================================================================

_lock = threading.Lock()


def _file() -> Path:
    return Path(config.LOCAL_STORE_FILE)


def _load() -> dict:
    path = _file()
    if not path.exists():
        return {"users": {}, "summaries": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data.setdefault("users", {})
        data.setdefault("summaries", {})
        return data
    except (OSError, ValueError) as e:
        log.error("Local store unreadable (%s); starting empty", e)
        return {"users": {}, "summaries": {}}


def _save(data: dict) -> None:
    path = _file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, default=_encode), encoding="utf-8")
        tmp.replace(path)  # atomic on the same disk, so a crash can't leave half a file
    except OSError as e:
        raise StoreError(f"Could not write local store: {e}") from e


def _encode(value):
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"Cannot serialise {type(value).__name__}")


def _file_user(data: dict, user_id: str) -> dict:
    user = data["users"].setdefault(user_id, {"bookmarks": [], "history": []})
    return user


def _with_datetimes(user: dict) -> dict:
    """The file stores read_at as an ISO string; callers expect datetime."""
    def as_datetime(value):
        return datetime.fromisoformat(value) if isinstance(value, str) else value

    history = [{"article": e["article"], "read_at": as_datetime(e["read_at"])} for e in user.get("history", [])]
    return {"bookmarks": list(user.get("bookmarks", [])), "history": history}


# =====================================================================
# Users
# =====================================================================

def get_user(user_id: str) -> dict:
    """{bookmarks: [Article], history: [{article, read_at}]} (history oldest -> newest)."""
    try:
        doc = _mongo(lambda: db.users.find_one({"_id": user_id})) or {}
        return {"bookmarks": doc.get("bookmarks", []), "history": doc.get("history", [])}
    except _Unavailable:
        with _lock:
            return _with_datetimes(_load()["users"].get(user_id, {}))


def add_bookmark(user_id: str, article: dict) -> None:
    """Insert at the front; any older copy of the same article is removed first."""
    def op():
        db.users.update_one({"_id": user_id}, {"$pull": {"bookmarks": {"id": article["id"]}}}, upsert=True)
        db.users.update_one(
            {"_id": user_id},
            {"$push": {"bookmarks": {"$each": [article], "$position": 0, "$slice": BOOKMARK_LIMIT}}},
        )
    try:
        _mongo(op)
    except _Unavailable:
        with _lock:
            data = _load()
            user = _file_user(data, user_id)
            user["bookmarks"] = [article] + [b for b in user["bookmarks"] if b["id"] != article["id"]]
            user["bookmarks"] = user["bookmarks"][:BOOKMARK_LIMIT]
            _save(data)


def remove_bookmark(user_id: str, article_id: str) -> None:
    try:
        _mongo(lambda: db.users.update_one({"_id": user_id}, {"$pull": {"bookmarks": {"id": article_id}}}))
    except _Unavailable:
        with _lock:
            data = _load()
            user = _file_user(data, user_id)
            user["bookmarks"] = [b for b in user["bookmarks"] if b["id"] != article_id]
            _save(data)


def add_history(user_id: str, article: dict, read_at: datetime) -> None:
    """Append; only the newest HISTORY_LIMIT entries are kept."""
    entry = {"article": article, "read_at": read_at}
    try:
        _mongo(lambda: db.users.update_one(
            {"_id": user_id},
            {"$push": {"history": {"$each": [entry], "$slice": -HISTORY_LIMIT}}},
            upsert=True,
        ))
    except _Unavailable:
        with _lock:
            data = _load()
            user = _file_user(data, user_id)
            user["history"] = (user["history"] + [entry])[-HISTORY_LIMIT:]
            _save(data)


def clear_history(user_id: str) -> None:
    try:
        _mongo(lambda: db.users.update_one({"_id": user_id}, {"$set": {"history": []}}))
    except _Unavailable:
        with _lock:
            data = _load()
            _file_user(data, user_id)["history"] = []
            _save(data)


# =====================================================================
# Summaries
# =====================================================================

def get_summary(article_id: str) -> dict | None:
    try:
        doc = _mongo(lambda: db.summaries.find_one({"_id": article_id}))
    except _Unavailable:
        with _lock:
            doc = _load()["summaries"].get(article_id)
    if doc:
        return {"bullets": doc["bullets"], "engine": doc["engine"]}
    return None


def save_summary(article_id: str, bullets: list[str], engine: str, created_at: datetime) -> None:
    doc = {"_id": article_id, "bullets": bullets, "engine": engine, "created_at": created_at}
    try:
        _mongo(lambda: db.summaries.replace_one({"_id": article_id}, doc, upsert=True))
    except _Unavailable:
        try:
            with _lock:
                data = _load()
                data["summaries"][article_id] = doc
                _save(data)
        except StoreError as e:
            log.warning("Summary not cached: %s", e)  # a summary cache miss is harmless
