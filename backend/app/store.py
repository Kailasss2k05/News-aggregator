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
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from app import config, db
from app.models import Article, Summary

log = logging.getLogger(__name__)

HISTORY_LIMIT = 50
DOUBLE_CLICK_WINDOW = timedelta(minutes=1)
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


def _good_article(article) -> bool:
    try:
        Article.model_validate(article)
        return True
    except ValidationError:
        return False


def _good_history_entry(entry) -> bool:
    try:
        has_time_zone = datetime.fromisoformat(entry["read_at"]).tzinfo is not None
        return has_time_zone and _good_article(entry["article"])
    except (KeyError, TypeError, ValueError):
        return False


def _good_summary(summary) -> bool:
    try:
        Summary.model_validate(summary)
        return True
    except ValidationError:
        return False


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _keep_good_records(data) -> dict:
    """A copy of the file's data without anything the app couldn't read."""
    data = _dict(data)
    return {
        "users": {
            user_id: {
                "bookmarks": [b for b in _list(_dict(user).get("bookmarks")) if _good_article(b)],
                "history": [h for h in _list(_dict(user).get("history")) if _good_history_entry(h)],
            }
            for user_id, user in _dict(data.get("users")).items()
        },
        "summaries": {key: s for key, s in _dict(data.get("summaries")).items() if _good_summary(s)},
    }


def _load() -> dict:
    path = _file()
    try:
        original = path.read_bytes()
    except FileNotFoundError:
        return {"users": {}, "summaries": {}}
    except OSError as e:  # e.g. no permission: the data may be fine, so don't start over
        raise StoreError(f"Could not read local store: {e}") from e

    try:
        data = json.loads(original)
    except ValueError:  # not JSON, or not even text
        data = None
    good = _keep_good_records(data)
    if good == data:
        return data

    # Damaged: keep a copy of the original, then carry on with the records that are fine.
    backup = path.with_name(f"{path.name}.corrupt-{time.time_ns()}")
    try:
        backup.write_bytes(original)
    except OSError as e:
        raise StoreError(f"Local store is damaged and could not be backed up: {e}") from e
    _save(good)
    log.error("Local store was damaged. Original kept at %s; continuing with its valid records.", backup)
    return good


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
        # One update, so it happens completely or not at all. ($pull then $push would lose the
        # bookmark if the second one failed.) The [ ] makes it an aggregation pipeline, which can
        # build the new list from the old one: [article] + every other bookmark.
        # $literal: store the article as it is, even if its text starts with "$".
        others = {"$filter": {
            "input": {"$ifNull": ["$bookmarks", []]},
            "as": "b",
            "cond": {"$ne": ["$$b.id", {"$literal": article["id"]}]},
        }}
        replace = [{"$set": {"bookmarks": {"$concatArrays": [{"$literal": [article]}, others]}}}]
        _mongo(lambda: db.users.update_one({"_id": user_id}, replace, upsert=True))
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


def add_history(user_id: str, article: dict, read_at: datetime) -> bool:
    """Append, keeping the newest HISTORY_LIMIT entries. False if the same article was
    already added in the last minute (a double click).

    The check and the append are one step, so two requests at the same moment can't both add it.
    """
    since = read_at - DOUBLE_CLICK_WINDOW
    if db.enabled():
        just_added = {"$elemMatch": {"article.id": article["id"], "read_at": {"$gt": since}}}
        entry = {"article": article, "read_at": read_at}

        def operation():
            # Make sure the user exists, so "no match" below can only mean "just added".
            db.users.update_one({"_id": user_id}, {"$setOnInsert": {"history": []}}, upsert=True)
            return db.users.update_one(
                {"_id": user_id, "history": {"$not": just_added}},
                {"$push": {"history": {"$each": [entry], "$slice": -HISTORY_LIMIT}}},
            )
        return _mongo(operation).matched_count == 1

    added = True

    def change(user):
        nonlocal added
        for entry in user["history"]:
            if entry["article"]["id"] == article["id"] and datetime.fromisoformat(entry["read_at"]) > since:
                added = False
                return
        entry = {"article": article, "read_at": read_at.isoformat()}
        user["history"] = (user["history"] + [entry])[-HISTORY_LIMIT:]
    _change_file_user(user_id, change)
    return added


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
