"""Bookmarks and reading history (R5).

One Mongo document per anonymous user:
  { _id: user_id, bookmarks: [Article, ...], history: [{article, read_at}, ...] }
Full article objects are stored (not just ids), so saved items still show
after the 15-minute article cache has expired.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Path
from pymongo.errors import PyMongoError

from app import db
from app.models import Article, HistoryEntry

router = APIRouter(prefix="/users", tags=["users"])

DB_DOWN = "Can't reach the database right now, so bookmarks and history are unavailable."
HISTORY_LIMIT = 50

# Anonymous UUID from the browser's localStorage. Length cap keeps junk out.
UserId = Path(..., min_length=1, max_length=64)


def load_user(user_id: str) -> dict:
    try:
        return db.users.find_one({"_id": user_id}) or {}
    except PyMongoError:
        raise HTTPException(status_code=503, detail=DB_DOWN)


# ---------- bookmarks ----------

@router.get("/{user_id}/bookmarks", response_model=list[Article])
def list_bookmarks(user_id: str = UserId):
    """Newest bookmark first."""
    return load_user(user_id).get("bookmarks", [])


@router.post("/{user_id}/bookmarks")
def add_bookmark(article: Article, user_id: str = UserId):
    try:
        # Remove any older copy of this article, then insert it at the front.
        # (Matching on id avoids duplicates even if the article text changed.)
        db.users.update_one({"_id": user_id}, {"$pull": {"bookmarks": {"id": article.id}}}, upsert=True)
        db.users.update_one(
            {"_id": user_id},
            {"$push": {"bookmarks": {"$each": [article.model_dump()], "$position": 0}}},
        )
    except PyMongoError:
        raise HTTPException(status_code=503, detail=DB_DOWN)
    return {"ok": True}


@router.delete("/{user_id}/bookmarks/{article_id}")
def remove_bookmark(article_id: str, user_id: str = UserId):
    try:
        db.users.update_one({"_id": user_id}, {"$pull": {"bookmarks": {"id": article_id}}})
    except PyMongoError:
        raise HTTPException(status_code=503, detail=DB_DOWN)
    return {"ok": True}


# ---------- history ----------

@router.get("/{user_id}/history", response_model=list[HistoryEntry])
def list_history(user_id: str = UserId):
    """Stored oldest -> newest, returned newest first."""
    return list(reversed(load_user(user_id).get("history", [])))


@router.post("/{user_id}/history")
def add_history(article: Article, user_id: str = UserId):
    now = datetime.now(timezone.utc)
    history = load_user(user_id).get("history", [])

    # Ignore double clicks: skip if this article was added in the last minute.
    for entry in history[-10:]:
        if entry["article"]["id"] == article.id and now - entry["read_at"] < timedelta(minutes=1):
            return {"ok": True, "skipped": True}

    try:
        db.users.update_one(
            {"_id": user_id},
            # $slice keeps only the newest HISTORY_LIMIT entries.
            {"$push": {"history": {"$each": [{"article": article.model_dump(), "read_at": now}],
                                   "$slice": -HISTORY_LIMIT}}},
            upsert=True,
        )
    except PyMongoError:
        raise HTTPException(status_code=503, detail=DB_DOWN)
    return {"ok": True}
