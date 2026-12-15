"""Content aggregation pipeline (R4).

fetch (NewsAPI + GNews) -> normalise -> dedupe -> sort newest first -> cache in Mongo -> paginate.
Falls back to mock_articles.json when there are no keys or every provider fails.
"""
import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from app import config, db

log = logging.getLogger(__name__)

# UI key -> provider category names
CATEGORY_MAP = {
    "tech":    {"newsapi": "technology", "gnews": "technology"},
    "finance": {"newsapi": "business",   "gnews": "business"},
    "global":  {"newsapi": "general",    "gnews": "world"},
    "sports":  {"newsapi": "sports",     "gnews": "sports"},
}
CATEGORIES = list(CATEGORY_MAP)

CACHE_TTL = timedelta(minutes=15)
HTTP_TIMEOUT = 8  # seconds
MOCK_FILE = Path(__file__).resolve().parent.parent / "data" / "mock_articles.json"

# id -> article, filled every time a pool is built. Used later by summarize/chat.
ARTICLE_INDEX: dict[str, dict] = {}

# category -> (built_at, pool). In-process layer in front of Mongo so scrolling
# doesn't hit Mongo (or wait for its timeout when it's down) on every page.
_memory_cache: dict[str, tuple[datetime, list[dict]]] = {}


# ---------- normalisation ----------

def make_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def clean_content(text: str | None) -> str:
    """Free plans truncate content like '... [+1234 chars]'. Strip that suffix."""
    if not text:
        return ""
    return re.sub(r"\s*\[\+\d+ chars\]\s*$", "", text).strip()


def normalize(raw: dict, category: str, image_field: str) -> dict | None:
    """Turn one provider article into our unified Article dict.

    NewsAPI and GNews use the same field names except the image
    ('urlToImage' vs 'image'), so one function handles both.
    """
    url = raw.get("url")
    title = (raw.get("title") or "").strip()
    if not url or not title or title == "[Removed]":  # NewsAPI returns '[Removed]' placeholders
        return None
    return {
        "id": make_id(url),
        "title": title,
        "description": (raw.get("description") or "").strip(),
        "content": clean_content(raw.get("content")),
        "url": url,
        "image": raw.get(image_field) or None,
        "source": (raw.get("source") or {}).get("name") or "Unknown",
        "category": category,
        "published_at": raw.get("publishedAt") or "",
    }


# ---------- providers ----------

def fetch_newsapi(category: str) -> list[dict]:
    if not config.NEWSAPI_KEY:
        return []
    try:
        resp = requests.get(
            "https://newsapi.org/v2/top-headlines",
            params={
                "country": "us",
                "category": CATEGORY_MAP[category]["newsapi"],
                "pageSize": 50,
                "apiKey": config.NEWSAPI_KEY,
            },
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        raw_articles = resp.json().get("articles", [])
        return [a for a in (normalize(r, category, "urlToImage") for r in raw_articles) if a]
    except Exception as e:
        log.warning("NewsAPI failed for %s: %s", category, type(e).__name__)  # never log the key
        return []


def fetch_gnews(category: str) -> list[dict]:
    if not config.GNEWS_API_KEY:
        return []
    try:
        resp = requests.get(
            "https://gnews.io/api/v4/top-headlines",
            params={
                "category": CATEGORY_MAP[category]["gnews"],
                "lang": "en",
                "max": 10,
                "apikey": config.GNEWS_API_KEY,
            },
            timeout=HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        raw_articles = resp.json().get("articles", [])
        return [a for a in (normalize(r, category, "image") for r in raw_articles) if a]
    except Exception as e:
        log.warning("GNews failed for %s: %s", category, type(e).__name__)
        return []


def load_mock(category: str) -> list[dict]:
    try:
        with open(MOCK_FILE, encoding="utf-8") as f:
            articles = json.load(f)
        return [a for a in articles if a.get("category") == category]
    except Exception as e:
        log.error("Could not read mock data: %s", e)
        return []


# ---------- cache ----------

def read_cache(category: str) -> list[dict] | None:
    """Return cached articles if fresher than CACHE_TTL, else None."""
    try:
        doc = db.articles_cache.find_one({"_id": category})
        if doc and datetime.now(timezone.utc) - doc["fetched_at"] < CACHE_TTL:
            return doc["articles"]
    except Exception as e:
        log.warning("Mongo cache read failed: %s", type(e).__name__)
    return None


def write_cache(category: str, articles: list[dict]) -> None:
    try:
        db.articles_cache.replace_one(
            {"_id": category},
            {"_id": category, "articles": articles, "fetched_at": datetime.now(timezone.utc)},
            upsert=True,
        )
    except Exception as e:
        log.warning("Mongo cache write failed: %s", type(e).__name__)


# ---------- pipeline ----------

def get_pool(category: str) -> list[dict]:
    """All articles for one category, newest first.

    Lookup order: memory cache -> Mongo cache -> live providers -> mock file.
    """
    cached = _memory_cache.get(category)
    if cached and datetime.now(timezone.utc) - cached[0] < CACHE_TTL:
        return cached[1]

    pool = read_cache(category)

    if pool is None:
        fetched = fetch_newsapi(category) + fetch_gnews(category)
        # Dedupe by id (= hash of URL); first one wins.
        unique = {}
        for article in fetched:
            unique.setdefault(article["id"], article)
        pool = sorted(unique.values(), key=lambda a: a["published_at"], reverse=True)
        if pool:
            write_cache(category, pool)  # only cache real API results, never mock data

    if not pool:
        pool = sorted(load_mock(category), key=lambda a: a["published_at"], reverse=True)

    _memory_cache[category] = (datetime.now(timezone.utc), pool)
    for article in pool:
        ARTICLE_INDEX[article["id"]] = article
    return pool


def search(q: str, match_all: bool = True) -> list[dict]:
    """Keyword search across all categories.

    match_all=True : every word must appear; newest first.
    match_all=False: any word may appear; ranked by score, where earlier words
                     count more ("RAM prices": RAM matters more than prices).
    Whole-word match, so "ai" doesn't match "said" or "again".
    """
    patterns = [re.compile(rf"\b{re.escape(w)}\b", re.IGNORECASE) for w in q.split()]
    scored = {}
    for category in CATEGORIES:
        for a in get_pool(category):
            text = f"{a['title']} {a['description']} {a['content']}"
            matched = [i for i, p in enumerate(patterns) if p.search(text)]
            if len(matched) == len(patterns) or (not match_all and matched):
                score = sum(len(patterns) - i for i in matched)
                scored.setdefault(a["id"], (score, a))
    ranked = sorted(scored.values(), key=lambda s: (s[0], s[1]["published_at"]), reverse=True)
    return [a for _, a in ranked]


def get_articles(category: str, page: int, page_size: int, q: str | None = None) -> dict:
    pool = search(q) if q else get_pool(category)
    start = (page - 1) * page_size
    return {
        "articles": pool[start:start + page_size],
        "page": page,
        "has_more": page * page_size < len(pool),
    }
