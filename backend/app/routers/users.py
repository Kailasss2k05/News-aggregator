"""Bookmarks and reading history (R5).

One document per anonymous user:
  { _id: user_id, bookmarks: [Article, ...], history: [{article, read_at}, ...] }
Full article objects are stored (not just ids), so saved items still show
after the 15-minute article cache has expired.

Storage goes through app.store. If the store fails, the answer is 503, never an empty list.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Path, Query

from app import store
from app.models import Article, ArticlePage, HistoryEntry
from app.services import recommender

router = APIRouter(prefix="/users", tags=["users"])

STORE_DOWN = "Can't save or load your bookmarks and history right now. Please try again."

# Anonymous UUID from the browser's localStorage. Length and charset caps keep junk out.
UserId = Path(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def load_user(user_id: str) -> dict:
    try:
        return store.get_user(user_id)
    except store.StoreError:
        raise HTTPException(status_code=503, detail=STORE_DOWN)


def run(op, *args) -> None:
    try:
        op(*args)
    except store.StoreError:
        raise HTTPException(status_code=503, detail=STORE_DOWN)


# ---------- bookmarks ----------

@router.get("/{user_id}/bookmarks", response_model=list[Article])
def list_bookmarks(user_id: str = UserId):
    """Newest bookmark first."""
    return load_user(user_id)["bookmarks"]


@router.post("/{user_id}/bookmarks")
def add_bookmark(article: Article, user_id: str = UserId):
    run(store.add_bookmark, user_id, article.model_dump())
    return {"ok": True}


@router.delete("/{user_id}/bookmarks/{article_id}")
def remove_bookmark(article_id: str, user_id: str = UserId):
    run(store.remove_bookmark, user_id, article_id)
    return {"ok": True}


# ---------- history ----------

@router.get("/{user_id}/history", response_model=list[HistoryEntry])
def list_history(user_id: str = UserId):
    """Stored oldest -> newest, returned newest first."""
    return list(reversed(load_user(user_id)["history"]))


@router.post("/{user_id}/history")
def add_history(article: Article, user_id: str = UserId):
    now = datetime.now(timezone.utc)
    history = load_user(user_id)["history"]

    # Ignore double clicks: skip if this article was added in the last minute.
    for entry in history[-10:]:
        if entry["article"]["id"] == article.id and now - entry["read_at"] < timedelta(minutes=1):
            return {"ok": True, "skipped": True}

    run(store.add_history, user_id, article.model_dump(), now)
    return {"ok": True}


@router.delete("/{user_id}/history")
def clear_history(user_id: str = UserId):
    run(store.clear_history, user_id)
    return {"ok": True}


# ---------- personalised feed ----------

@router.get("/{user_id}/for-you", response_model=ArticlePage)
def for_you(
    user_id: str = UserId,
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=50),
):
    """Articles ranked by similarity to what this user read and bookmarked.
    With no history yet, it falls back to the newest stories from every category."""
    return recommender.for_you(load_user(user_id), page, page_size)
