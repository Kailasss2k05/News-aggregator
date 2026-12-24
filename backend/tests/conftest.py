"""Shared fixtures.

Every test runs offline: no API keys, no Groq, and the local JSON file (in a temp
folder) as storage. Tests that need Mongo swap in mongomock collections with the
`mongo` fixture. The real circuit breaker in db.py runs in both cases.
"""
import os

os.environ["SIMULATE_LATENCY"] = "0"
os.environ["NEWSAPI_KEY"] = ""
os.environ["GNEWS_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""

import mongomock  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from app import config, db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import aggregator, summarizer  # noqa: E402


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LOCAL_STORE_FILE", str(tmp_path / "store.json"))
    monkeypatch.setattr(config, "NEWSAPI_KEY", "")
    monkeypatch.setattr(config, "GNEWS_API_KEY", "")
    monkeypatch.setattr(summarizer, "groq_client", None)
    monkeypatch.setattr(db, "_enabled", False)  # local file, unless a test uses `mongo`
    monkeypatch.setattr(db, "_is_open", False)
    monkeypatch.setattr(aggregator, "GNEWS_INTERVAL", 0)
    aggregator._memory_cache.clear()
    aggregator._search_cache.clear()
    aggregator._search_locks.clear()
    aggregator.ARTICLE_INDEX.clear()
    yield


@pytest.fixture
def mongo(monkeypatch):
    """Use a test database and mark Mongo up. It is mongomock (in memory), or a real
    server if TEST_MONGODB_URI is set, as in CI."""
    uri = os.getenv("TEST_MONGODB_URI")
    client = MongoClient(uri, tz_aware=True, serverSelectionTimeoutMS=5000) if uri else mongomock.MongoClient(tz_aware=True)
    client.drop_database("news_aggregator_tests")
    database = client["news_aggregator_tests"]
    monkeypatch.setattr(db, "users", database["users"])
    monkeypatch.setattr(db, "summaries", database["summaries"])
    monkeypatch.setattr(db, "articles_cache", database["articles_cache"])
    monkeypatch.setattr(db, "_enabled", True)
    return database


@pytest.fixture
def client():
    return TestClient(app)


def make_article(i=1, category="tech", title=None, **extra):
    article = {
        "id": f"id{i:014d}",
        "title": title or f"Article number {i} about chips",
        "description": f"Description of article {i}.",
        "content": "",
        "url": f"https://example.com/{i}",
        "image": None,
        "source": "Test Wire",
        "category": category,
        "published_at": f"2026-12-{10 + i % 15:02d}T10:00:00Z",
    }
    article.update(extra)
    return article
