"""What happens to saved data when MongoDB or the local file misbehaves."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pymongo.errors import AutoReconnect, ServerSelectionTimeoutError, WriteError

from app import config, db, store
from tests.conftest import make_article

URL = "/api/users/u/bookmarks"


def ids(response):
    return [b["id"] for b in response.json()]


class Failing:
    """Stands in for a collection: every operation raises `error`."""

    def __init__(self, error):
        self.error, self.calls = error, 0

    def _fail(self, *args, **kwargs):
        self.calls += 1
        raise self.error

    find_one = update_one = replace_one = _fail


# ---------- Mongo fails while the server runs ----------

@pytest.mark.parametrize("error", [AutoReconnect("blip"), ServerSelectionTimeoutError("down")])
def test_outage_gives_503_and_never_loses_data(client, mongo, monkeypatch, error):
    first, second = make_article(1), make_article(2)
    client.post(URL, json=first)
    client.post("/api/users/u/history", json=first)
    working = db.users

    monkeypatch.setattr(db, "users", Failing(error))
    assert client.get(URL).status_code == 503  # not an empty list
    assert client.post(URL, json=second).status_code == 503  # not a false "ok"
    assert client.delete(f"{URL}/{first['id']}").status_code == 503
    assert client.delete("/api/users/u/history").status_code == 503
    assert not Path(config.LOCAL_STORE_FILE).exists()

    monkeypatch.setattr(db, "users", working)
    monkeypatch.setattr(db, "_next_probe", 0.0)  # as if RETRY_AFTER had passed
    assert ids(client.get(URL)) == [first["id"]]
    assert len(client.get("/api/users/u/history").json()) == 1


def test_breaker_fails_fast_then_recovers(mongo, monkeypatch):
    down = Failing(ServerSelectionTimeoutError("down"))
    monkeypatch.setattr(db, "users", down)
    for _ in range(5):
        with pytest.raises(store.StoreError):
            store.get_user("u")
    assert down.calls == 1  # the other four did not wait for Mongo

    monkeypatch.setattr(db, "users", mongo["users"])
    with pytest.raises(store.StoreError):
        store.get_user("u")  # still inside the RETRY_AFTER window
    monkeypatch.setattr(db, "_next_probe", 0.0)
    store.get_user("u")  # the probe works...
    store.get_user("u")  # ...so the breaker is closed again


def test_window_is_retry_after_seconds(mongo, monkeypatch):
    monkeypatch.setattr(db, "users", Failing(ServerSelectionTimeoutError("down")))
    with pytest.raises(store.StoreError):
        store.get_user("u")
    assert 0 < db._next_probe - time.monotonic() <= db.RETRY_AFTER


def test_only_one_request_probes_a_dead_mongo(mongo, monkeypatch):
    calls = []

    def slow_failure():
        calls.append(1)
        time.sleep(0.2)
        raise ServerSelectionTimeoutError("down")

    monkeypatch.setattr(db, "_is_open", True)
    monkeypatch.setattr(db, "_next_probe", 0.0)

    def attempt():
        with pytest.raises(db.MongoDown):
            db.call(slow_failure)

    threads = [threading.Thread(target=attempt) for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(calls) == 1


def test_one_users_bad_write_does_not_affect_others(client, mongo, monkeypatch):
    client.post(URL, json=make_article(1))
    monkeypatch.setattr(db.users, "update_one", Failing(WriteError("document too large")).update_one)
    assert client.post("/api/users/other/bookmarks", json=make_article(2)).status_code == 503
    assert ids(client.get(URL)) == [make_article(1)["id"]]


def test_summaries_still_work_during_an_outage(client, mongo, monkeypatch):
    monkeypatch.setattr(db, "summaries", Failing(AutoReconnect("blip")))
    article = make_article(1)
    reply = client.post(f"/api/articles/{article['id']}/summarize", json={"article": article})
    assert reply.status_code == 200 and len(reply.json()["bullets"]) == 3


def test_failed_rebookmark_keeps_the_old_bookmark(client, mongo, monkeypatch):
    """Regression: replacing took two updates; if the second failed, the bookmark was gone."""
    article = make_article(1)
    client.post(URL, json=article)
    real = db.users.update_one

    for failing_call in (1, 2):
        calls = []

        def drops_connection(*args, **kwargs):
            calls.append(1)
            if len(calls) == failing_call:
                raise AutoReconnect("connection dropped")
            return real(*args, **kwargs)

        monkeypatch.setattr(db.users, "update_one", drops_connection)
        client.post(URL, json=article)
        assert ids(client.get(URL)) == [article["id"]]


def test_article_text_is_stored_exactly(client, mongo):
    article = make_article(1, title="$bookmarks", description="$$ROOT costs $5")
    client.post(URL, json=article)
    assert client.get(URL).json() == [article]


@pytest.mark.parametrize("backend", ["file", "mongo"])
def test_simultaneous_reads_are_saved_once(request, backend):
    """Regression: the double-click check used to run before, and separately from, the save."""
    if backend == "mongo":
        request.getfixturevalue("mongo")
    now, results = datetime.now(timezone.utc), []
    threads = [
        threading.Thread(target=lambda: results.append(store.add_history("u", make_article(1), now))) for _ in range(8)
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [False] * 7 + [True]
    assert len(store.get_user("u")["history"]) == 1

    assert store.add_history("u", make_article(2), now)  # another article is fine
    assert store.add_history("u", make_article(1), now + timedelta(minutes=2))  # and so is reading it again later
    assert len(store.get_user("u")["history"]) == 3


# ---------- choosing the backend at startup ----------

@pytest.mark.parametrize("setting, answers, expected", [
    ("auto", True, True), ("auto", False, False), ("mongo", False, True), ("file", True, False),
])
def test_backend_is_chosen_once(monkeypatch, setting, answers, expected):
    class Client:
        class admin:
            @staticmethod
            def command(_name):
                if not answers:
                    raise ServerSelectionTimeoutError("down")

    monkeypatch.setattr(config, "STORAGE", setting)
    monkeypatch.setattr(db, "client", Client)
    monkeypatch.setattr(db, "_enabled", None)
    assert db.enabled() is expected
    monkeypatch.setattr(config, "STORAGE", "file" if expected else "mongo")
    assert db.enabled() is expected  # no switching while the server runs


# ---------- local file ----------

@pytest.mark.parametrize("damaged", [
    '{"users": {"u": {"bookm', "[]", '{"users": null}', '{"users": {"u": null}, "summaries": {}}',
])
def test_damaged_file_is_kept_aside_not_overwritten(client, damaged):
    path = Path(config.LOCAL_STORE_FILE)
    path.write_text(damaged)
    assert client.get(URL).json() == []
    assert client.post(URL, json=make_article(1)).status_code == 200
    assert ids(client.get(URL)) == [make_article(1)["id"]]
    backups = list(path.parent.glob("*.corrupt-*"))
    assert [b.read_text() for b in backups] == [damaged]


GOOD = {"article": make_article(1), "read_at": "2026-12-24T10:00:00+00:00"}


@pytest.mark.parametrize("bad", [
    {"article": make_article(2)},  # no read_at
    {"article": make_article(2), "read_at": "yesterday"},
    {"article": make_article(2), "read_at": "2026-12-24T10:00:00"},  # no time zone
    {"article": {"id": "x"}, "read_at": GOOD["read_at"]},
    {"read_at": GOOD["read_at"]},
    None,
])
def test_bad_records_are_dropped_and_good_ones_kept(client, bad):
    path = Path(config.LOCAL_STORE_FILE)
    user = {"bookmarks": [{"id": "x"}, None, make_article(1)], "history": [GOOD, bad]}
    summaries = {"ok": {"bullets": ["a", "b", "c"], "engine": "groq"}, "bad": {"engine": "groq"}, "none": None}
    original = json.dumps({"users": {"u": user}, "summaries": summaries})
    path.write_text(original)

    assert ids(client.get(URL)) == [make_article(1)["id"]]
    assert [h["article"]["id"] for h in client.get("/api/users/u/history").json()] == [make_article(1)["id"]]
    assert client.post("/api/users/u/history", json=make_article(3)).status_code == 200
    assert client.get("/api/users/u/for-you").status_code == 200
    assert store.get_summary("ok") and store.get_summary("bad") is None
    assert [b.read_text() for b in path.parent.glob("*.corrupt-*")] == [original]  # one backup, not one per request


def test_healthy_file_is_left_alone(client):
    client.post(URL, json=make_article(1))
    client.post("/api/users/u/history", json=make_article(1))
    store.save_summary("s", ["a", "b", "c"], "groq", None)
    assert store.get_summary("s")
    assert not list(Path(config.LOCAL_STORE_FILE).parent.glob("*.corrupt-*"))


def test_unreadable_file_gives_503(client):
    Path(config.LOCAL_STORE_FILE).mkdir()  # a folder where the file should be
    assert client.get(URL).status_code == 503


def test_failed_write_gives_503(client):
    Path(config.LOCAL_STORE_FILE).with_suffix(".tmp").mkdir()  # the temp file can't be created
    assert client.post(URL, json=make_article(1)).status_code == 503


@pytest.mark.parametrize("backend", ["file", "mongo"])
def test_history_is_capped(client, request, backend):
    if backend == "mongo":
        request.getfixturevalue("mongo")
    for i in range(store.HISTORY_LIMIT + 5):
        client.post("/api/users/u/history", json=make_article(i))
    history = client.get("/api/users/u/history").json()
    assert len(history) == store.HISTORY_LIMIT
    assert history[0]["article"]["id"] == make_article(store.HISTORY_LIMIT + 4)["id"]
