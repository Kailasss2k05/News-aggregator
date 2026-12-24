"""Personalisation: the "For You" feed and "More like this".

No ML library needed. Each article becomes a bag of keywords (title +
description, stopwords removed). Rare words matter more than common ones
(IDF weighting), so "semiconductor" says more about a reader than "week".

For You:  profile = keywords of what the user read (history) and saved
          (bookmarks, counted double, since saving is a stronger signal).
          Recent reads count more than old ones. Every unseen article is
          scored by how much its keywords overlap the profile.
Related:  the same overlap, measured between one article and every other.
"""
import math
from collections import Counter

from app.services import aggregator
from app.services.summarizer import words_of

BOOKMARK_WEIGHT = 2.0
RECENCY_DECAY = 0.97  # each older history entry counts 3% less
CATEGORY_WEIGHT = 2.0  # how much "reads a lot of Tech" counts next to keyword overlap
MIN_RELATED = 0.15     # below this similarity an article isn't really "like this"

# Words common in headlines that say nothing about the topic.
GENERIC = {
    "several", "many", "some", "use", "uses", "used", "make", "makes", "made", "take", "takes", "set", "sets",
    "week", "weeks", "year", "years", "day", "days", "today", "yesterday", "first", "last", "next", "top",
    "big", "back", "high", "low", "lower", "higher", "amid", "after", "ahead", "while", "within", "one", "two",
    "three", "say", "report", "reports", "news", "update", "latest", "way", "ways", "time", "plan", "plans",
}


def keywords(article: dict) -> set[str]:
    text = f"{article.get('title', '')} {article.get('description', '')}"
    # Two-letter words are kept on purpose: "AI", "EV", "UK" carry a lot of meaning.
    return {w for w in words_of(text) if len(w) >= 2 and not w.isdigit() and w not in GENERIC}


def idf_table(articles: list[dict]) -> dict[str, float]:
    """log(N / documents containing the word): rare words get higher weight."""
    doc_freq = Counter(w for a in articles for w in keywords(a))
    n = len(articles) or 1
    return {w: math.log((n + 1) / (df + 1)) + 1 for w, df in doc_freq.items()}


def build_profile(user: dict) -> tuple[Counter, Counter, set[str]]:
    """(keyword weights, category weights, ids the user has already seen)."""
    words, categories, seen = Counter(), Counter(), set()
    history = list(reversed(user.get("history", [])))  # newest first
    for i, entry in enumerate(history):
        article = entry["article"]
        weight = RECENCY_DECAY ** i
        seen.add(article["id"])
        categories[article.get("category")] += weight
        for w in keywords(article):
            words[w] += weight
    for article in user.get("bookmarks", []):
        seen.add(article["id"])
        categories[article.get("category")] += BOOKMARK_WEIGHT
        for w in keywords(article):
            words[w] += BOOKMARK_WEIGHT
    return words, categories, seen


def _interleave_newest(pools: list[list[dict]]) -> list[dict]:
    """Round-robin across categories so a cold start shows a mix, not just one topic."""
    out = []
    for i in range(max((len(p) for p in pools), default=0)):
        out += [p[i] for p in pools if i < len(p)]
    return out


def for_you(user: dict, page: int, page_size: int) -> dict:
    pools = [aggregator.get_pool(c) for c in aggregator.CATEGORIES]
    candidates = [a for pool in pools for a in pool]
    words, categories, seen = build_profile(user)

    if not words:
        return aggregator.paginate(_interleave_newest(pools), page, page_size)

    idf = idf_table(candidates)
    total_cat = sum(categories.values()) or 1

    def score(a: dict) -> float:
        kw = keywords(a)
        overlap = sum(words[w] * idf.get(w, 1) for w in kw if w in words)
        topic = categories.get(a["category"], 0) / total_cat  # 0..1 share of reading in this category
        return overlap / math.sqrt(len(kw) or 1) + CATEGORY_WEIGHT * topic

    unseen = {a["id"]: a for a in candidates if a["id"] not in seen}.values()
    ranked = sorted(unseen, key=lambda a: (score(a), a["published_at"]), reverse=True)
    return aggregator.paginate(ranked, page, page_size)


def related(article: dict, limit: int = 4) -> list[dict]:
    """Articles that share the most (IDF-weighted) keywords with this one."""
    candidates = [a for a in aggregator.all_pools() if a["id"] != article["id"]]
    target = keywords(article)
    if not target or not candidates:
        return []
    idf = idf_table(candidates + [article])

    def similarity(a: dict) -> float:
        kw = keywords(a)
        shared = sum(idf.get(w, 1) for w in target & kw)
        return shared / math.sqrt(len(kw) * len(target) or 1)

    scored = [(similarity(a), a) for a in candidates]
    scored = [s for s in scored if s[0] >= MIN_RELATED]
    scored.sort(key=lambda s: (s[0], s[1]["published_at"]), reverse=True)

    # Same story from two outlets would be near-identical: keep one per title.
    seen_titles, out = set(), []
    for _, a in scored:
        title = a["title"].lower()
        if title in seen_titles or title == article["title"].lower():
            continue
        seen_titles.add(title)
        out.append(a)
        if len(out) == limit:
            break
    return out
