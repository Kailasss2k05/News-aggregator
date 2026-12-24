"""Personalisation: the "For You" feed and "More like this".

No ML library needed. Each article becomes a bag of keywords (title +
description, stopwords removed). Rare words matter more than common ones
(IDF weighting), so "semiconductor" says more about a reader than "week".

For You:  profile = keywords of what the user read (history) and saved
          (bookmarks, counted double, since saving is a stronger signal).
          Recent reads count more than old ones. Every unseen article gets
          keyword match (0..1) + share of the user's reading in its category (0..1).
Related:  articles that share keywords with this one. A shared word from another
          category is often a coincidence, so there we ask for two.
"""
import math
import re
from collections import Counter

from app.services import aggregator
from app.services.summarizer import words_of

BOOKMARK_WEIGHT = 2.0
RECENCY_DECAY = 0.97  # each older history entry counts 3% less

# Common English and news wording that says nothing about the topic
# (added to the summariser's STOPWORDS, which words_of already removes).
GENERIC = set(
    "what who whom whose when where why how which while because though although until since during before "
    "within without between among against through across around amid ahead behind under above below near off "
    "out up down away back again once ever never always often still yet already now soon later today "
    "yesterday tomorrow all any both each every few many much several some other another such own same too "
    "very really only even everything everyone something someone anything nothing here us me my "
    "be get gets getting got go goes going gone went come comes came make makes making made take takes "
    "taking took give gives gave put see sees seen saw look looks know knows known think want wants need "
    "needs use uses used using keep keeps let show shows find finds found tell tells told ask asks call "
    "calls called say saying report reports reported reportedly according announce announces announced "
    "reveal reveals revealed explain explains explained set sets "
    "one two three four five first second third last next top best big biggest high higher low lower long "
    "good great better least less day days week weeks month months year years time times hour hours "
    "way ways thing things lot part plan plans people company companies official officials "
    "read respond responded request comment "  # "did not respond to a request for comment"
    "news story update updates latest live breaking exclusive opinion analysis watch video photos "
    "don't doesn't didn't isn't aren't won't can't it's that's here's what's there's".split()
)


def headline(article: dict) -> str:
    """Title without the publisher that NewsAPI appends ("... - The New York Times").
    Otherwise every CNN story would look related to every other CNN story."""
    title = article.get("title", "")
    main, separator, last = title.rpartition(" - ")
    return main if separator and len(last.split()) <= 5 else title


def keywords(article: dict) -> set[str]:
    text = f"{headline(article)} {article.get('description', '')}".replace("\u2019", "'")
    words = (re.sub(r"'s$", "", w.strip("'")) for w in words_of(text))
    # Two-letter words are kept on purpose: "AI", "EV", "UK" carry a lot of meaning.
    return {w for w in words if len(w) >= 2 and not w.isdigit() and w not in GENERIC}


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
    pools = aggregator.pools_by_category()
    candidates = [a for pool in pools for a in pool]
    words, categories, seen = build_profile(user)

    if not words:
        return aggregator.paginate(_interleave_newest(pools), page, page_size)

    idf = idf_table(candidates)
    total_cat = sum(categories.values()) or 1

    def keyword_match(a: dict) -> float:
        kw = keywords(a)
        return sum(words[w] * idf[w] for w in kw if w in words) / math.sqrt(len(kw) or 1)

    unseen = list({a["id"]: a for a in candidates if a["id"] not in seen}.values())
    match = {a["id"]: keyword_match(a) for a in unseen}
    # Scale to 0..1. Raw sums grow with every article read and would drown the category part.
    best = max(match.values(), default=0) or 1

    def score(a: dict) -> float:
        return match[a["id"]] / best + categories[a["category"]] / total_cat

    ranked = sorted(unseen, key=lambda a: (score(a), a["published_at"]), reverse=True)
    return aggregator.paginate(ranked, page, page_size)


def related(article: dict, limit: int = 4) -> list[dict]:
    """Articles that share the most (IDF-weighted) keywords with this one."""
    candidates = [a for a in aggregator.all_pools() if a["id"] != article["id"]]
    target = keywords(article)
    if not target or not candidates:
        return []
    idf = idf_table(candidates + [article])

    scored = []
    for a in candidates:
        kw = keywords(a)
        shared = target & kw
        needed = 1 if a["category"] == article.get("category") else 2
        if len(shared) >= needed:
            similarity = sum(idf[w] for w in shared) / math.sqrt(len(kw) * len(target))
            scored.append((similarity, a))
    scored.sort(key=lambda s: (s[0], s[1]["published_at"]), reverse=True)

    # Same story from two outlets would be near-identical: keep one per title.
    seen_titles, out = {headline(article).lower()}, []
    for _, a in scored:
        title = headline(a).lower()
        if title in seen_titles:
            continue
        seen_titles.add(title)
        out.append(a)
        if len(out) == limit:
            break
    return out
