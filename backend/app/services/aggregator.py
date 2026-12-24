"""Content aggregation pipeline (R4).

fetch (NewsAPI + GNews, in parallel) -> normalise -> dedupe -> sort newest first
-> cache (memory + Mongo) -> paginate.

Fallbacks, in order: fresh cache -> live providers -> stale cache -> mock_articles.json.
Search also asks the providers' own search endpoints, so it isn't limited to headlines.
"""
import hashlib
import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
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
SEARCH_TTL = timedelta(minutes=10)
HTTP_TIMEOUT = 8  # seconds
INDEX_LIMIT = 5000  # max articles remembered for summarize/chat lookups
MOCK_FILE = Path(__file__).resolve().parent.parent / "data" / "mock_articles.json"

# id -> article, filled every time a pool is built. Used later by summarize/chat.
ARTICLE_INDEX: dict[str, dict] = {}

# category -> (built_at, pool). In-process layer in front of Mongo so scrolling
# doesn't hit Mongo (or wait for its timeout when it's down) on every page.
_memory_cache: dict[str, tuple[datetime, list[dict]]] = {}

# query -> (fetched_at, live search results), so repeated searches don't burn API quota.
_search_cache: dict[str, tuple[datetime, list[dict]]] = {}

# One lock per category: if ten requests hit a cold tab at once, only one
# of them calls the providers; the rest wait and reuse its result.
_locks = {c: threading.Lock() for c in CATEGORY_MAP}

# Shared pool for parallel HTTP calls (2 providers x 4 categories at most).
_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="fetch")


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

def _get_json(url: str, params: dict, name: str) -> list[dict]:
    """GET a provider endpoint and return its raw `articles` list ([] on any error)."""
    try:
        resp = requests.get(url, params=params, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        return resp.json().get("articles", []) or []
    except Exception as e:
        log.warning("%s failed: %s", name, type(e).__name__)  # never log the key (it's in the URL)
        return []


def fetch_newsapi(category: str) -> list[dict]:
    if not config.NEWSAPI_KEY:
        return []
    raw = _get_json(
        "https://newsapi.org/v2/top-headlines",
        {"country": "us", "category": CATEGORY_MAP[category]["newsapi"], "pageSize": 50, "apiKey": config.NEWSAPI_KEY},
        f"NewsAPI ({category})",
    )
    return [a for a in (normalize(r, category, "urlToImage") for r in raw) if a]


def fetch_gnews(category: str) -> list[dict]:
    if not config.GNEWS_API_KEY:
        return []
    raw = _get_json(
        "https://gnews.io/api/v4/top-headlines",
        {"category": CATEGORY_MAP[category]["gnews"], "lang": "en", "max": 10, "apikey": config.GNEWS_API_KEY},
        f"GNews ({category})",
    )
    return [a for a in (normalize(r, category, "image") for r in raw) if a]


# Search results come without a category, so guess one from the text.
CATEGORY_HINTS = {
    "tech": "ai tech technology software app apps chip chips startup google apple microsoft meta openai "
            "nvidia cyber robot robots smartphone iphone android computer internet data cloud",
    "finance": "market markets stock stocks shares economy economic bank banks inflation rate rates investor "
               "investors earnings revenue profit trade tariff tariffs dollar rupee bitcoin crypto finance business",
    "sports": "match game games cup league team teams player players coach score season cricket football "
              "soccer tennis olympics nba nfl ipl tournament championship goal",
}
CATEGORY_HINTS = {c: set(words.split()) for c, words in CATEGORY_HINTS.items()}


def guess_category(article: dict) -> str:
    words = set(re.findall(r"[a-z]+", f"{article['title']} {article['description']}".lower()))
    scores = {c: len(words & hints) for c, hints in CATEGORY_HINTS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "global"


def search_newsapi(q: str) -> list[dict]:
    if not config.NEWSAPI_KEY:
        return []
    raw = _get_json(
        "https://newsapi.org/v2/everything",
        {"q": q, "language": "en", "sortBy": "publishedAt", "pageSize": 30, "apiKey": config.NEWSAPI_KEY},
        "NewsAPI search",
    )
    return [a for a in (normalize(r, "global", "urlToImage") for r in raw) if a]


def search_gnews(q: str) -> list[dict]:
    if not config.GNEWS_API_KEY:
        return []
    raw = _get_json(
        "https://gnews.io/api/v4/search",
        {"q": q, "lang": "en", "max": 10, "sortby": "publishedAt", "apikey": config.GNEWS_API_KEY},
        "GNews search",
    )
    return [a for a in (normalize(r, "global", "image") for r in raw) if a]


def live_search(q: str) -> list[dict]:
    """Provider search for a query, cached for SEARCH_TTL. [] without API keys."""
    if not (config.NEWSAPI_KEY or config.GNEWS_API_KEY):
        return []
    key = q.lower()
    cached = _search_cache.get(key)
    if cached and datetime.now(timezone.utc) - cached[0] < SEARCH_TTL:
        return cached[1]

    results = merge(*_executor.map(lambda fetch: fetch(q), (search_newsapi, search_gnews)))
    for a in results:
        a["category"] = guess_category(a)
    remember(results)
    if len(_search_cache) > 200:  # keep memory bounded
        _search_cache.clear()
    _search_cache[key] = (datetime.now(timezone.utc), results)
    return results


def shift_to_now(articles: list[dict]) -> list[dict]:
    """Move mock timestamps so the newest one is an hour old (keeps the demo feeling live)."""
    times = [datetime.fromisoformat(a["published_at"].replace("Z", "+00:00")) for a in articles if a.get("published_at")]
    if not times:
        return articles
    offset = datetime.now(timezone.utc) - timedelta(hours=1) - max(times)
    shifted = []
    for a in articles:
        a = dict(a)
        if a.get("published_at"):
            t = datetime.fromisoformat(a["published_at"].replace("Z", "+00:00")) + offset
            a["published_at"] = t.strftime("%Y-%m-%dT%H:%M:%SZ")
        shifted.append(a)
    return shifted


def load_mock(category: str) -> list[dict]:
    try:
        with open(MOCK_FILE, encoding="utf-8") as f:
            articles = json.load(f)
        return shift_to_now([a for a in articles if a.get("category") == category])
    except Exception as e:
        log.error("Could not read mock data: %s", e)
        return []


# ---------- cache ----------

def read_cache(category: str) -> tuple[list[dict], bool] | None:
    """(articles, is_fresh) from Mongo, or None if there is no usable cache."""
    if not db.available():
        return None
    try:
        doc = db.articles_cache.find_one({"_id": category})
        if doc and doc.get("articles"):
            fresh = datetime.now(timezone.utc) - doc["fetched_at"] < CACHE_TTL
            return doc["articles"], fresh
    except Exception as e:
        log.warning("Mongo cache read failed: %s", type(e).__name__)
        db.mark_down()
    return None


def write_cache(category: str, articles: list[dict]) -> None:
    if not db.available():
        return
    try:
        db.articles_cache.replace_one(
            {"_id": category},
            {"_id": category, "articles": articles, "fetched_at": datetime.now(timezone.utc)},
            upsert=True,
        )
    except Exception as e:
        log.warning("Mongo cache write failed: %s", type(e).__name__)
        db.mark_down()


# ---------- pipeline ----------

def merge(*lists: list[dict]) -> list[dict]:
    """Dedupe by id (= hash of URL, first one wins) and sort newest first."""
    unique = {}
    for articles in lists:
        for a in articles:
            unique.setdefault(a["id"], a)
    return sorted(unique.values(), key=lambda a: a["published_at"], reverse=True)


def remember(articles: list[dict]) -> None:
    """Index articles by id so summarize/chat can find them later."""
    if len(ARTICLE_INDEX) > INDEX_LIMIT:
        ARTICLE_INDEX.clear()  # simple bound; the next pool build refills it
    for a in articles:
        ARTICLE_INDEX[a["id"]] = a


def _fresh_memory(category: str) -> list[dict] | None:
    cached = _memory_cache.get(category)
    if cached and datetime.now(timezone.utc) - cached[0] < CACHE_TTL:
        return cached[1]
    return None


def get_pool(category: str) -> list[dict]:
    """All articles for one category, newest first.

    Lookup order: memory cache -> fresh Mongo cache -> live providers
    -> stale Mongo cache -> mock file.
    """
    pool = _fresh_memory(category)
    if pool is not None:
        return pool

    with _locks[category]:
        pool = _fresh_memory(category)  # another request may have built it while we waited
        if pool is not None:
            return pool

        cached = read_cache(category)
        if cached and cached[1]:
            pool = cached[0]
        else:
            # Both providers at the same time instead of one after the other.
            pool = merge(*_executor.map(lambda fetch: fetch(category), (fetch_newsapi, fetch_gnews)))
            if pool:
                write_cache(category, pool)  # only cache real API results, never mock data
            elif cached:
                log.info("Providers returned nothing for %s; serving the stale cache", category)
                pool = cached[0]

        if not pool:
            pool = merge(load_mock(category))

        _memory_cache[category] = (datetime.now(timezone.utc), pool)
        remember(pool)
        return pool


def all_pools() -> list[dict]:
    """Every category's pool, built in parallel when they're cold."""
    return [a for pool in _executor.map(get_pool, CATEGORIES) for a in pool]


def _patterns(q: str) -> list[re.Pattern]:
    return [re.compile(rf"\b{re.escape(w)}\b", re.IGNORECASE) for w in q.split()]


def search(q: str, match_all: bool = True, live: bool = True) -> list[dict]:
    """Keyword search across all categories plus (with API keys) the providers' search.

    match_all=True : every word must appear; newest first.
    match_all=False: any word may appear; ranked by score, where earlier words
                     count more ("RAM prices": RAM matters more than prices).
    Whole-word match, so "ai" doesn't match "said" or "again".
    """
    patterns = _patterns(q)
    if not patterns:
        return []
    candidates = all_pools()
    if live:
        candidates += live_search(q)

    scored = {}
    for a in candidates:
        text = f"{a['title']} {a['description']} {a['content']}"
        matched = [i for i, p in enumerate(patterns) if p.search(text)]
        if len(matched) == len(patterns) or (not match_all and matched):
            score = sum(len(patterns) - i for i in matched)
            scored.setdefault(a["id"], (score, a))
    ranked = sorted(scored.values(), key=lambda s: (s[0], s[1]["published_at"]), reverse=True)
    return [a for _, a in ranked]


def paginate(pool: list[dict], page: int, page_size: int) -> dict:
    start = (page - 1) * page_size
    return {
        "articles": pool[start:start + page_size],
        "page": page,
        "has_more": page * page_size < len(pool),
    }


def get_articles(category: str, page: int, page_size: int, q: str | None = None) -> dict:
    return paginate(search(q) if q else get_pool(category), page, page_size)
