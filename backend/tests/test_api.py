
from app.services import aggregator, summarizer
from tests.conftest import make_article


def test_health(client):
    data = client.get("/api/health").json()
    assert data["status"] == "ok" and data["sources"] == ["mock"] and data["storage"] == "local-file"


def test_articles_endpoint_and_bad_category(client):
    data = client.get("/api/articles", params={"category": "Tech", "page_size": 2}).json()
    assert len(data["articles"]) == 2 and data["has_more"] is True
    assert client.get("/api/articles", params={"category": "weather"}).status_code == 400


# ---------- summaries ----------

def test_extractive_summary_always_has_three_bullets():
    tiny = make_article(title="Short title", description="", content="")
    bullets = summarizer.extractive_summary(tiny)
    assert len(bullets) == 3 and all(b.strip() for b in bullets)


def test_summarize_unknown_article_needs_body(client):
    assert client.post("/api/articles/nope/summarize").status_code == 404
    a = make_article()
    data = client.post(f"/api/articles/{a['id']}/summarize", json={"article": a}).json()
    assert data["engine"] == "extractive" and len(data["bullets"]) == 3


class FakeGroq:
    def __init__(self, content):
        self.content = content
        self.chat = self
        self.completions = self

    def create(self, **kwargs):
        msg = type("M", (), {"content": self.content})
        choice = type("C", (), {"message": msg})
        return type("R", (), {"choices": [choice]})


def test_groq_summary_is_validated_and_cached(monkeypatch, client):
    a = make_article(2)
    monkeypatch.setattr(summarizer, "groq_client", FakeGroq('{"bullets": ["- one", "2. two", "three"]}'))
    data = client.post(f"/api/articles/{a['id']}/summarize", json={"article": a}).json()
    assert data == {"bullets": ["one", "two", "three"], "engine": "groq"}

    # Cached: a broken LLM afterwards doesn't matter.
    monkeypatch.setattr(summarizer, "groq_client", FakeGroq("not json"))
    assert client.post(f"/api/articles/{a['id']}/summarize", json={"article": a}).json()["engine"] == "groq"


def test_bad_groq_output_falls_back(monkeypatch):
    monkeypatch.setattr(summarizer, "groq_client", FakeGroq('{"bullets": ["only one"]}'))
    assert summarizer.summarize(make_article(3))["engine"] == "extractive"


# ---------- bookmarks and history (file store, then Mongo) ----------

def _bookmark_flow(client):
    uid = "user-1"
    a1, a2 = make_article(1), make_article(2)
    client.post(f"/api/users/{uid}/bookmarks", json=a1)
    client.post(f"/api/users/{uid}/bookmarks", json=a2)
    client.post(f"/api/users/{uid}/bookmarks", json=a1)  # re-bookmark moves it to the front, no duplicate
    assert [b["id"] for b in client.get(f"/api/users/{uid}/bookmarks").json()] == [a1["id"], a2["id"]]
    client.delete(f"/api/users/{uid}/bookmarks/{a1['id']}")
    assert [b["id"] for b in client.get(f"/api/users/{uid}/bookmarks").json()] == [a2["id"]]


def _history_flow(client):
    uid = "user-2"
    a1, a2 = make_article(1), make_article(2)
    assert client.post(f"/api/users/{uid}/history", json=a1).json() == {"ok": True}
    assert client.post(f"/api/users/{uid}/history", json=a1).json()["skipped"] is True  # double click
    client.post(f"/api/users/{uid}/history", json=a2)
    history = client.get(f"/api/users/{uid}/history").json()
    assert [h["article"]["id"] for h in history] == [a2["id"], a1["id"]]  # newest first
    client.delete(f"/api/users/{uid}/history")
    assert client.get(f"/api/users/{uid}/history").json() == []


def test_bookmarks_with_file_store(client):
    _bookmark_flow(client)


def test_history_with_file_store(client):
    _history_flow(client)


def test_bookmarks_with_mongo(client, mongo):
    _bookmark_flow(client)
    assert mongo["users"].find_one({"_id": "user-1"})


def test_history_with_mongo(client, mongo):
    _history_flow(client)


def test_file_store_survives_restart(client, tmp_path):
    client.post("/api/users/u/bookmarks", json=make_article(5))
    from app import store
    assert store.get_user("u")["bookmarks"][0]["id"] == make_article(5)["id"]  # read back from disk


def test_invalid_user_id_rejected(client):
    assert client.get("/api/users/bad%20id!/bookmarks").status_code == 422


# ---------- personalisation ----------

def test_for_you_cold_start_mixes_categories(client):
    data = client.get("/api/users/new-user/for-you", params={"page_size": 4}).json()
    assert {a["category"] for a in data["articles"]} == {"tech", "finance", "global", "sports"}


def test_for_you_follows_reading_and_hides_seen(client):
    feed = client.get("/api/articles", params={"category": "sports"}).json()["articles"]
    for a in feed[:2]:
        client.post("/api/users/fan/history", json=a)
    ranked = client.get("/api/users/fan/for-you", params={"page_size": 3}).json()["articles"]
    assert ranked[0]["category"] == "sports"
    assert not {a["id"] for a in feed[:2]} & {a["id"] for a in ranked}


def test_related_articles(client):
    tech = client.get("/api/articles", params={"category": "tech"}).json()["articles"][0]
    related = client.post(f"/api/articles/{tech['id']}/related", json={"article": tech}).json()["articles"]
    assert related and tech["id"] not in {a["id"] for a in related}


# ---------- chat ----------

def ask(client, message, uid="chat-user"):
    return client.post("/api/chat/assistant", json={"user_id": uid, "message": message}).json()


def test_assistant_intents(client):
    assert ask(client, "show me sports news")["action"] == {"type": "switch_tab", "value": "sports"}
    found = ask(client, "find news about AI")
    assert found["action"]["type"] == "search" and found["articles"]
    assert "no bookmarks" in ask(client, "summarize my bookmarks")["reply"]
    assert "I can help with" in ask(client, "hello there")["reply"]


def test_small_talk_costs_no_api_calls(client, monkeypatch):
    calls = []
    monkeypatch.setattr(aggregator, "live_search", lambda q: calls.append(q) or [])
    ask(client, "you are funny")
    assert calls == []


def test_assistant_history_today(client):
    a = make_article(7)
    client.post("/api/users/chat-user/history", json=a)
    reply = ask(client, "what did I read today?")
    assert a["id"] in [x["id"] for x in reply["articles"]]


def test_assistant_digest(client):
    client.post("/api/users/chat-user/bookmarks", json=make_article(8))
    assert "Digest of your bookmarks" in ask(client, "summarize my bookmarks")["reply"]


def test_ask_article_fallback(client):
    a = make_article(9, description="The chip launches in March next year. Prices were not announced today.")
    data = client.post("/api/chat/article", json={"article": a, "question": "When does the chip launch?"}).json()
    assert data["engine"] == "extractive" and "March" in data["answer"]


def test_brief(client):
    data = client.post("/api/chat/brief", json={"category": "finance"}).json()
    assert data["engine"] == "extractive" and "Finance brief" in data["script"]
    assert client.post("/api/chat/brief", json={"category": "nonsense"}).status_code == 200
