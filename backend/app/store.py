"""Persistence for users (bookmarks, history) and summaries.

There are two backends: MongoDB, or one local JSON file for laptops and demos
without Mongo. Which one is used is decided once at startup (see db.enabled).

If Mongo is in use and then fails, user operations raise StoreError and the API
answers 503. They do NOT switch to the file: the user's bookmarks would seem to
vanish, and changes made during the outage would be lost when Mongo came back.
"""
import json
import logging
import threading
import time
from datetime import datetime
from pathlib import Path

from app import config, db

log = logging.getLogger(__name__)

HISTORY_LIMIT = 50
FILE_SUMMARY_LIMIT = 500  # the whole file is rewritten on each save, so keep it small


class StoreError(Exception):
    """The data could not be read or saved."""


def _mongo(operation):
    try:
        return db.call(operation)
    except db.MongoDown as e:
        raise StoreError(f"MongoDB: {e}") from e


# =====================================================================
# Local JSON file: {"users": {id: {bookmarks, history}}, "summaries": {id: {...}}}
# =====================================================================

# One process only: with several server workers, use Mongo.
_lock = threading.Lock()


def _file() -> Path:
    return Path(config.LOCAL_STORE_FILE)


def _is_valid(data) -> bool:
    if not isinstance(data, dict):
        return False
    users, summaries = data.get("users"), data.get("summaries")
    return isinstance(users, dict) and isinstance(summaries, dict) and all(
        isinstance(u, dict) and isinstance(u.get("bookmarks"), list) and isinstance(u.get("history"), list)
        for u in users.values()
    )


def _load() -> dict:
    path = _file()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"users": {}, "summaries": {}}
    except UnicodeDecodeError:
        text = ""  # not a text file: handled as damaged below
    except OSError as e:  # e.g. no permission: the data may be fine, so don't start over
        raise StoreError(f"Could not read local store: {e}") from e

    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if _is_valid(data):
        return data

    # Damaged file: move it aside (never overwrite it) and start empty.
    backup = path.with_name(f"{path.name}.corrupt-{int(time.time())}")
    try:
        path.replace(backup)
    except OSError as e:
        raise StoreError(f"Local store is damaged and could not be moved: {e}") from e
    log.error("Local store was damaged. Kept a copy at %s and started empty.", backup)
    return {"users": {}, "summaries": {}}


def _save(data: dict) -> None:
    path = _file()
    tmp = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)  # atomic on the same disk, so a crash can't leave half a file
    except OSError as e:
        raise StoreError(f"Could not write local store: {e}") from e


def _change_file_user(user_id: str, change) -> None:
    """Load the file, let `change(user)` modify one user, save it."""
    with _lock:
        data = _load()
        change(data["users"].setdefault(user_id, {"bookmarks": [], "history": []}))
        _save(data)


# =====================================================================
# Users
# =====================================================================

def get_user(user_id: str) -> dict:
    """{bookmarks: [Article], history: [{article, read_at}]} (history oldest -> newest)."""
    if db.enabled():
        doc = _mongo(lambda: db.users.find_one({"_id": user_id})) or {}
        return {"bookmarks": doc.get("bookmarks", []), "history": doc.get("history", [])}

    with _lock:
        user = _load()["users"].get(user_id, {"bookmarks": [], "history": []})
    # JSON has no date type, so read_at is stored as text.
    history = [{**e, "read_at": datetime.fromisoformat(e["read_at"])} for e in user["history"]]
    return {"bookmarks": user["bookmarks"], "history": history}


def add_bookmark(user_id: str, article: dict) -> None:
    """Insert at the front; any older copy of the same article is removed first."""
    if db.enabled():
        def operation():
            db.users.update_one({"_id": user_id}, {"$pull": {"bookmarks": {"id": article["id"]}}}, upsert=True)
            db.users.update_one({"_id": user_id}, {"$push": {"bookmarks": {"$each": [article], "$position": 0}}})
        _mongo(operation)
        return

    def change(user):
        user["bookmarks"] = [article] + [b for b in user["bookmarks"] if b["id"] != article["id"]]
    _change_file_user(user_id, change)


def remove_bookmark(user_id: str, article_id: str) -> None:
    if db.enabled():
        _mongo(lambda: db.users.update_one({"_id": user_id}, {"$pull": {"bookmarks": {"id": article_id}}}))
        return

    def change(user):
        user["bookmarks"] = [b for b in user["bookmarks"] if b["id"] != article_id]
    _change_file_user(user_id, change)


def add_history(user_id: str, article: dict, read_at: datetime) -> None:
    """Append; only the newest HISTORY_LIMIT entries are kept."""
    if db.enabled():
        entry = {"article": article, "read_at": read_at}
        push = {"$push": {"history": {"$each": [entry], "$slice": -HISTORY_LIMIT}}}
        _mongo(lambda: db.users.update_one({"_id": user_id}, push, upsert=True))
        return

    def change(user):
        entry = {"article": article, "read_at": read_at.isoformat()}
        user["history"] = (user["history"] + [entry])[-HISTORY_LIMIT:]
    _change_file_user(user_id, change)


def clear_history(user_id: str) -> None:
    if db.enabled():
        _mongo(lambda: db.users.update_one({"_id": user_id}, {"$set": {"history": []}}))
        return

    def change(user):
        user["history"] = []
    _change_file_user(user_id, change)


# =====================================================================
# Summaries: only a cache, so a failure here is logged and ignored
# =====================================================================

def get_summary(article_id: str) -> dict | None:
    try:
        if db.enabled():
            doc = _mongo(lambda: db.summaries.find_one({"_id": article_id}))
        else:
            with _lock:
                doc = _load()["summaries"].get(article_id)
    except StoreError as e:
        log.warning("Summary cache not read: %s", e)
        return None
    return {"bullets": doc["bullets"], "engine": doc["engine"]} if doc else None


def save_summary(article_id: str, bullets: list[str], engine: str, created_at: datetime) -> None:
    try:
        if db.enabled():
            doc = {"_id": article_id, "bullets": bullets, "engine": engine, "created_at": created_at}
            _mongo(lambda: db.summaries.replace_one({"_id": article_id}, doc, upsert=True))
            return
        with _lock:
            data = _load()
            data["summaries"][article_id] = {"bullets": bullets, "engine": engine}
            # dicts keep insertion order, so this drops the oldest ones
            data["summaries"] = dict(list(data["summaries"].items())[-FILE_SUMMARY_LIMIT:])
            _save(data)
    except StoreError as e:
        log.warning("Summary not cached: %s", e)
