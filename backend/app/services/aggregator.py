"""Content aggregation pipeline (R4).

fetch (NewsAPI + GNews, in parallel) -> normalise -> dedupe -> sort newest first
-> cache (memory + Mongo) -> paginate.

Fallbacks, in order: fresh cache -> live providers -> last good result (memory, then
Mongo) -> mock_articles.json.
Search also asks the providers' own search endpoints, so it isn't limited to headlines.
"""
import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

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
FAILURE_TTL = timedelta(minutes=2)  # after a provider failure, try again this soon
HTTP_TIMEOUT = 8  # seconds
INDEX_LIMIT = 5000  # max articles remembered for summarize/chat lookups
MOCK_FILE = Path(__file__).resolve().parent.parent / "data" / "mock_articles.json"

# id -> article, filled every time a pool is built. Used later by summarize/chat.
ARTICLE_INDEX: dict[str, dict] = {}



class Cached(NamedTuple):
    expires_at: datetime
    articles: list[dict]
    is_real: bool = True  # False = mock data


# category -> pool. In-process layer in front of Mongo so scrolling doesn't hit
# Mongo on every page. Expired entries are kept: they are the fallback when the
# providers fail.
_memory_cache: dict[str, Cached] = {}

# query -> live search results, so repeated searches don't burn API quota.
_search_cache: dict[str, Cached] = {}

# One lock per category: if ten requests hit a cold tab at once, only one
# of them calls the providers; the rest wait and reuse its result.
_locks = {c: threading.Lock() for c in CATEGORY_MAP}

# The same idea for searches: one lock per query, created on demand.
_search_locks: dict[str, threading.Lock] = {}
_search_locks_guard = threading.Lock()

# TWO thread pools, on purpose. A task in _pool_executor (build a category) waits
# for tasks in _http_executor (call a provider). If both shared one pool, the waiting
# tasks could take every thread and the HTTP calls could never start: a deadlock.
# Rule: a task must never wait for another task in its own pool.
_pool_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="category")
_http_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="http")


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


def normalize_all(raw_articles: list, category: str, image_field: str) -> list[dict]:
    """Normalise a provider's list, skipping items that don't have the expected shape."""
    articles = []
    for raw in raw_articles:
        try:
            article = normalize(raw, category, image_field)
        except (AttributeError, TypeError):
            log.warning("Skipped a malformed article")
            continue
        if article:
            articles.append(article)
    return articles


# ---------- providers ----------

# Each fetch_*/search_* function returns a list of articles ([] if there is no key),
# or None if the call FAILED. Callers need the difference: "no results" can be
# cached for a long time, a failure can't.

def _get_json(url: str, params: dict, name: str) -> list | None:
    """GET a provider endpoint and return its raw `articles` list, or None on any error."""
    try:
        resp = requests.get(url, params=params, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        return resp.json().get("articles") or []
    except Exception as e:
        log.warning("%s failed: %s", name, type(e).__name__)  # never log the key (it's in the URL)
        return None


# GNews's free plan allows 1 request per second (more gives HTTP 429), so calls
# are spaced out: each one reserves the next free time slot and sleeps until then.
GNEWS_INTERVAL = 1.1  # seconds
_gnews_lock = threading.Lock()
_gnews_next_slot = 0.0


def _wait_for_gnews_slot() -> None:
    global _gnews_next_slot
    with _gnews_lock:
        now = time.monotonic()
        slot = max(now, _gnews_next_slot)
        _gnews_next_slot = slot + GNEWS_INTERVAL
    time.sleep(slot - now)  # outside the lock, so others can reserve their slot meanwhile


def _newsapi(endpoint: str, params: dict, category: str) -> list[dict] | None:
    if not config.NEWSAPI_KEY:
        return []
    raw = _get_json(f"https://newsapi.org/v2/{endpoint}", {**params, "apiKey": config.NEWSAPI_KEY}, f"NewsAPI {endpoint}")
    return None if raw is None else normalize_all(raw, category, "urlToImage")


def _gnews(endpoint: str, params: dict, category: str) -> list[dict] | None:
    if not config.GNEWS_API_KEY:
        return []
    _wait_for_gnews_slot()
    params = {**params, "lang": "en", "max": 10, "apikey": config.GNEWS_API_KEY}
    raw = _get_json(f"https://gnews.io/api/v4/{endpoint}", params, f"GNews {endpoint}")
    return None if raw is None else normalize_all(raw, category, "image")


def fetch_newsapi(category: str) -> list[dict] | None:
    params = {"country": "us", "category": CATEGORY_MAP[category]["newsapi"], "pageSize": 50}
    return _newsapi("top-headlines", params, category)


def fetch_gnews(category: str) -> list[dict] | None:
    return _gnews("top-headlines", {"category": CATEGORY_MAP[category]["gnews"]}, category)


def search_newsapi(q: str) -> list[dict] | None:
    return _newsapi("everything", {"q": q, "language": "en", "sortBy": "publishedAt", "pageSize": 30}, "global")


def search_gnews(q: str) -> list[dict] | None:
    return _gnews("search", {"q": q, "sortby": "publishedAt"}, "global")


def _from_both(newsapi_call, gnews_call, arg: str) -> tuple[list[dict], bool]:
    """Call both providers at the same time -> (merged articles, did any call fail?)."""
    results = list(_http_executor.map(lambda call: call(arg), (newsapi_call, gnews_call)))
    return merge(*(r or [] for r in results)), None in results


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


def live_search(q: str) -> list[dict]:
    """Provider search for a query, cached for SEARCH_TTL. [] without API keys."""
    if not (config.NEWSAPI_KEY or config.GNEWS_API_KEY):
        return []
    key = q.lower()
    with _search_locks_guard:
        lock = _search_locks.setdefault(key, threading.Lock())

    with lock:  # identical searches at the same time share one provider call
        cached = _search_cache.get(key)
        if cached and _now() < cached.expires_at:
            return cached.articles

        results, failed = _from_both(search_newsapi, search_gnews, q)
        for a in results:
            a["category"] = guess_category(a)
        remember(results)
        if len(_search_cache) > 200:  # keep memory bounded
            _search_cache.clear()
            _search_locks.clear()
        _search_cache[key] = Cached(_now() + (FAILURE_TTL if failed else SEARCH_TTL), results)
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

def _now() -> datetime:
    return datetime.now(timezone.utc)


def read_cache(category: str) -> Cached | None:
    """The category's pool from Mongo (maybe expired), or None. Mongo is optional here."""
    try:
        doc = db.call(lambda: db.articles_cache.find_one({"_id": category}))
    except db.MongoDown:
        return None
    if not doc or not doc.get("articles"):
        return None
    return Cached(doc["fetched_at"] + CACHE_TTL, doc["articles"])


def write_cache(category: str, articles: list[dict]) -> None:
    doc = {"_id": category, "articles": articles, "fetched_at": _now()}
    try:
        db.call(lambda: db.articles_cache.replace_one({"_id": category}, doc, upsert=True))
    except db.MongoDown:
        pass  # the memory cache still has it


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
    return cached.articles if cached and _now() < cached.expires_at else None


def get_pool(category: str) -> list[dict]:
    """All articles for one category, newest first."""
    pool = _fresh_memory(category)
    if pool is not None:
        return pool

    with _locks[category]:
        pool = _fresh_memory(category)  # another request may have built it while we waited
        if pool is None:
            entry = _build_pool(category)
            _memory_cache[category] = entry
            remember(entry.articles)
            pool = entry.articles
        return pool


def _build_pool(category: str) -> Cached:
    """Fresh Mongo cache -> live providers -> last good result -> mock file."""
    saved = read_cache(category)
    if saved and _now() < saved.expires_at:
        return saved

    articles, failed = _from_both(fetch_newsapi, fetch_gnews, category)
    if articles:
        write_cache(category, articles)  # only cache real API results, never mock data
        return Cached(_now() + CACHE_TTL, articles)

    # Nothing came back. Old real news is better than mock news.
    expires_at = _now() + (FAILURE_TTL if failed else CACHE_TTL)
    previous = _memory_cache.get(category)
    if previous and previous.is_real:
        return Cached(expires_at, previous.articles)
    if saved:
        return Cached(expires_at, saved.articles)
    return Cached(expires_at, merge(load_mock(category)), is_real=False)


def pools_by_category() -> list[list[dict]]:
    """One pool per category, in CATEGORIES order, built in parallel when they're cold."""
    return list(_pool_executor.map(get_pool, CATEGORIES))


def all_pools() -> list[dict]:
    return [a for pool in pools_by_category() for a in pool]


def _plain(text: str) -> str:
    """Curly quotes -> straight ones, so "Tesla's" matches however it was typed."""
    return text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')


def _patterns(q: str) -> list[re.Pattern]:
    """One whole-word pattern per query word, ignoring punctuation around it.

    (?<!\\w) and (?!\\w) mean "no letter just before / after". Unlike \\b they also
    work for words that end in a symbol, such as C++.
    """
    words = [w.strip("\"'.,;:!?()") for w in _plain(q).split()]
    return [re.compile(rf"(?<!\w){re.escape(w)}(?!\w)", re.IGNORECASE) for w in words if w]


def search(q: str, match_all: bool = True, live: bool = True) -> list[dict]:
    """Keyword search across all categories plus (with API keys) the providers' search.

    match_all=True : every word must appear in our own articles.
    match_all=False: any word may appear; earlier words count more
                     ("RAM prices": RAM matters more than prices).
    Whole-word match, so "ai" doesn't match "said" or "again".

    Live results are always kept: the provider searched the full article, but we only
    receive a short piece of it, so the words may be missing from our copy. Those
    results rank below the ones where we can see the words.
    """
    patterns = _patterns(q)
    if not patterns:
        return []
    found = live_search(q) if live else []
    live_ids = {a["id"] for a in found}

    scored = {}
    for a in all_pools() + found:
        text = _plain(f"{a['title']} {a['description']} {a['content']}")
        matched = [i for i, p in enumerate(patterns) if p.search(text)]
        if a["id"] in live_ids or len(matched) == len(patterns) or (not match_all and matched):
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
