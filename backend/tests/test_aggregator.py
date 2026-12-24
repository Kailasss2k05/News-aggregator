import threading
import time
from datetime import datetime, timedelta, timezone

from app import config
from app.services import aggregator


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload


def raw(url, title="Headline", image_field="urlToImage", published="2026-12-20T10:00:00Z", content=None):
    return {
        "title": title, "description": "desc", "content": content, "url": url,
        image_field: "https://img/x.jpg", "source": {"name": "Wire"}, "publishedAt": published,
    }


# ---------- normalisation ----------

def test_clean_content_strips_truncation_suffix():
    assert aggregator.clean_content("Some text... [+1234 chars]") == "Some text..."
    assert aggregator.clean_content(None) == ""


def test_normalize_drops_removed_and_maps_fields():
    assert aggregator.normalize(raw("https://a", title="[Removed]"), "tech", "urlToImage") is None
    assert aggregator.normalize({"title": "No url"}, "tech", "urlToImage") is None
    a = aggregator.normalize(raw("https://a", image_field="image"), "tech", "image")
    assert a["image"] == "https://img/x.jpg" and a["source"] == "Wire" and a["id"] == aggregator.make_id("https://a")


def test_merge_dedupes_and_sorts_newest_first():
    old = {"id": "1", "published_at": "2026-01-01"}
    new = {"id": "2", "published_at": "2026-06-01"}
    dup = {"id": "1", "published_at": "2027-01-01"}
    assert [a["id"] for a in aggregator.merge([old, new], [dup])] == ["2", "1"]


# ---------- mock fallback ----------

def test_mock_fallback_has_recent_timestamps():
    pool = aggregator.get_pool("tech")
    assert pool and all(a["category"] == "tech" for a in pool)
    newest = datetime.fromisoformat(pool[0]["published_at"].replace("Z", "+00:00"))
    assert datetime.now(timezone.utc) - newest < timedelta(hours=2)


def test_pagination_has_no_duplicates():
    seen, page = [], 1
    while True:
        data = aggregator.get_articles("finance", page, 3)
        seen += [a["id"] for a in data["articles"]]
        if not data["has_more"]:
            break
        page += 1
    assert len(seen) == len(set(seen)) == len(aggregator.get_pool("finance"))


# ---------- live providers ----------

def test_providers_are_merged_deduped_and_cached(monkeypatch, mongo):
    monkeypatch.setattr(config, "NEWSAPI_KEY", "k1")
    monkeypatch.setattr(config, "GNEWS_API_KEY", "k2")

    def fake_get(url, params, timeout):
        if "newsapi" in url:
            return FakeResponse({"articles": [raw("https://same"), raw("https://n1", published="2026-12-22T00:00:00Z")]})
        return FakeResponse({"articles": [raw("https://same", image_field="image"), raw("https://g1", image_field="image")]})

    monkeypatch.setattr(aggregator.requests, "get", fake_get)
    pool = aggregator.get_pool("tech")
    assert [a["url"] for a in pool][0] == "https://n1"
    assert len(pool) == 3
    assert mongo["articles_cache"].find_one({"_id": "tech"})["articles"]


def test_stale_cache_beats_mock_when_providers_fail(monkeypatch, mongo):
    monkeypatch.setattr(config, "NEWSAPI_KEY", "k1")
    stale = [{**aggregator.normalize(raw("https://stale"), "tech", "urlToImage")}]
    mongo["articles_cache"].insert_one(
        {"_id": "tech", "articles": stale, "fetched_at": datetime.now(timezone.utc) - timedelta(hours=3)}
    )
    monkeypatch.setattr(aggregator.requests, "get", lambda *a, **k: FakeResponse({}, status=429))
    assert [a["url"] for a in aggregator.get_pool("tech")] == ["https://stale"]


def expire(category):
    old = aggregator._memory_cache[category]
    aggregator._memory_cache[category] = old._replace(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))


def test_failed_provider_keeps_the_old_headlines_without_mongo(monkeypatch):
    monkeypatch.setattr(config, "NEWSAPI_KEY", "k1")
    monkeypatch.setattr(aggregator.requests, "get", lambda *a, **k: FakeResponse({"articles": [raw("https://real")]}))
    assert [a["url"] for a in aggregator.get_pool("tech")] == ["https://real"]

    monkeypatch.setattr(aggregator.requests, "get", lambda *a, **k: FakeResponse({}, status=429))
    expire("tech")
    assert [a["url"] for a in aggregator.get_pool("tech")] == ["https://real"]
    left = aggregator._memory_cache["tech"].expires_at - datetime.now(timezone.utc)
    assert left <= aggregator.FAILURE_TTL  # tries again soon, not in 15 minutes

    monkeypatch.setattr(aggregator.requests, "get", lambda *a, **k: FakeResponse({"articles": [raw("https://newer")]}))
    expire("tech")
    assert [a["url"] for a in aggregator.get_pool("tech")] == ["https://newer"]


def test_overlapping_cold_requests_do_not_deadlock(monkeypatch):
    """Regression: get_pool and the HTTP calls once shared one thread pool. Two
    overlapping requests took every thread, and the server hung until a restart."""
    monkeypatch.setattr(aggregator, "read_cache", lambda category: time.sleep(0.02))
    threads = [threading.Thread(target=aggregator.all_pools, daemon=True) for _ in range(10)]
    [t.start() for t in threads]
    [t.join(5) for t in threads]
    assert not any(t.is_alive() for t in threads)


def test_malformed_items_are_skipped(monkeypatch):
    monkeypatch.setattr(config, "NEWSAPI_KEY", "k1")
    bad = [None, {**raw("https://b"), "source": "text"}, {**raw("https://c"), "title": 5}]
    monkeypatch.setattr(aggregator.requests, "get", lambda *a, **k: FakeResponse({"articles": bad + [raw("https://ok")]}))
    assert [a["url"] for a in aggregator.get_pool("tech")] == ["https://ok"]


def test_gnews_calls_are_spaced_out(monkeypatch):
    monkeypatch.setattr(config, "GNEWS_API_KEY", "k2")
    monkeypatch.setattr(aggregator, "GNEWS_INTERVAL", 0.1)
    monkeypatch.setattr(aggregator, "_gnews_next_slot", 0.0)
    times = []

    def fake_get(url, params, timeout):
        times.append(time.monotonic())
        return FakeResponse({"articles": [raw(f"https://{params['category']}")]})

    monkeypatch.setattr(aggregator.requests, "get", fake_get)
    aggregator.all_pools()
    gaps = [b - a for a, b in zip(sorted(times), sorted(times)[1:])]
    assert len(times) == 4 and min(gaps) > 0.08


def test_api_key_is_never_logged(monkeypatch, caplog):
    monkeypatch.setattr(config, "NEWSAPI_KEY", "SECRET-KEY")

    def fail(url, params, timeout):
        raise RuntimeError(f"bad url {url}?apiKey={params['apiKey']}")

    monkeypatch.setattr(aggregator.requests, "get", fail)
    aggregator.get_pool("tech")
    assert "failed" in caplog.text and "SECRET-KEY" not in caplog.text


def test_cold_pool_is_fetched_once_under_concurrency(monkeypatch):
    monkeypatch.setattr(config, "NEWSAPI_KEY", "k1")
    calls = []

    def slow_get(url, params, timeout):
        calls.append(url)
        time.sleep(0.2)
        return FakeResponse({"articles": [raw("https://x")]})

    monkeypatch.setattr(aggregator.requests, "get", slow_get)
    threads = [threading.Thread(target=aggregator.get_pool, args=("sports",)) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(calls) == 1


# ---------- search ----------

def test_search_is_whole_word():
    results = aggregator.search("AI")
    assert results
    for a in results:
        text = f"{a['title']} {a['description']} {a['content']}"
        assert " AI" in text or "AI " in text


def test_search_match_any_ranks_first_word_higher():
    results = aggregator.search("semiconductor zzzunknown", match_all=False)
    assert results and "semiconductor" in (results[0]["title"] + results[0]["description"] + results[0]["content"]).lower()
    assert aggregator.search("semiconductor zzzunknown") == []


def test_live_search_is_merged_and_categorised(monkeypatch):
    monkeypatch.setattr(config, "GNEWS_API_KEY", "k2")
    hits = []

    def fake_get(url, params, timeout):
        hits.append(url)
        if "search" in url:
            return FakeResponse({"articles": [raw("https://live", title="Cricket team wins the cup", image_field="image")]})
        return FakeResponse({"articles": []})

    monkeypatch.setattr(aggregator.requests, "get", fake_get)
    results = aggregator.search("cricket")
    live = [a for a in results if a["url"] == "https://live"]
    assert live and live[0]["category"] == "sports"
    searches = len([h for h in hits if "search" in h])
    aggregator.search("cricket")  # second time comes from the search cache
    assert len([h for h in hits if "search" in h]) == searches


def only_search_returns(monkeypatch, *titles):
    """GNews search returns these titles, headlines return nothing. -> list of search calls"""
    monkeypatch.setattr(config, "GNEWS_API_KEY", "k2")
    calls = []

    def fake_get(url, params, timeout):
        if "search" not in url:
            return FakeResponse({"articles": []})
        calls.append(params["q"])
        time.sleep(0.05)
        return FakeResponse({"articles": [raw(f"https://live/{t}", title=t, image_field="image") for t in titles]})

    monkeypatch.setattr(aggregator.requests, "get", fake_get)
    return calls


def test_live_results_are_kept_even_if_the_words_are_not_visible(monkeypatch):
    only_search_returns(monkeypatch, "Voters head to the polls", "Elections explained")
    titles = [a["title"] for a in aggregator.search("elections")]
    assert titles == ["Elections explained", "Voters head to the polls"]  # visible match ranks first


def test_identical_searches_share_one_call(monkeypatch):
    calls = only_search_returns(monkeypatch, "Result")
    threads = [threading.Thread(target=aggregator.search, args=("budget",)) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert calls == ["budget"]


def test_failed_search_is_retried_soon(monkeypatch):
    monkeypatch.setattr(config, "GNEWS_API_KEY", "k2")
    monkeypatch.setattr(aggregator.requests, "get", lambda *a, **k: FakeResponse({}, status=500))
    aggregator.live_search("budget")
    assert aggregator._search_cache["budget"].expires_at - datetime.now(timezone.utc) <= aggregator.FAILURE_TTL


def test_punctuation_in_queries():
    text = "Tesla\u2019s C++ team and the U.S. economy: interest rates rise"
    for query in ("Tesla's", "C++", "U.S. economy", '"interest rates"', "\u201crates\u201d"):
        assert all(p.search(aggregator._plain(text)) for p in aggregator._patterns(query)), query
    assert not aggregator._patterns("C")[0].search("Cat")
    assert aggregator.search('""') == []
