"""Ranking checks on a small fixed pool, so a broken formula is noticed."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services import aggregator, recommender
from tests.conftest import make_article

POOL = {
    "tech": [
        ("nvidia", "Nvidia unveils faster chip for data centers - CNN", "The company says demand is strong."),
        ("amd", "AMD answers Nvidia with a cheaper chip - Reuters", "Data centers are the target."),
        ("game", "Nintendo console sales jump - CNN", "The company says more units will ship."),
    ],
    "finance": [
        ("stock", "Nvidia chip exports worry investors - CNBC", "Shares fell."),
        ("food", "Walmart recalls frozen food - Associated Press", "Officials said nobody is ill."),
    ],
    "global": [("war", "Drones hit the capital overnight - Associated Press", "Officials said five people died.")],
    "sports": [
        ("nba", "Lakers win on Curry injury night - ESPN", "Basketball fans stunned."),
        ("nba2", "Warriors wait on Curry injury scan - ESPN", "Basketball season at risk."),
        ("golf", "Golf open delayed by rain - ESPN", "Play resumes Sunday."),
    ],
}


@pytest.fixture(autouse=True)
def pool(offline):
    later = datetime.now(timezone.utc) + timedelta(hours=1)
    articles = {}
    for category, items in POOL.items():
        built = []
        for key, title, text in items:
            # Each article is newer than the one before, so "newest first" alone gives the wrong order.
            day = len(articles) + len(built)
            built.append(make_article(day, category, title, id=key, description=text))
        aggregator._memory_cache[category] = aggregator.Cached(later, built)
        articles.update({a["id"]: a for a in built})
    return articles


def related(article):
    return [a["id"] for a in recommender.related(article)]


def for_you(*read, bookmarks=()):
    history = [{"article": a} for a in read]
    return [a["id"] for a in recommender.for_you({"history": history, "bookmarks": list(bookmarks)}, 1, 50)["articles"]]


def test_related_is_ordered_by_similarity(pool):
    # amd shares nvidia + chip + data + centers; stock (another category) shares nvidia + chip.
    assert related(pool["nvidia"]) == ["amd", "stock"]


def test_publisher_and_boilerplate_do_not_relate_articles(pool):
    assert related(pool["food"]) == []  # shares only "Associated Press" and "officials said" with `war`
    assert "game" not in related(pool["nvidia"])  # shares only "CNN" and "the company says"


def test_one_shared_word_is_not_enough_across_categories(pool):
    pool["golf"]["title"] = "Golf chip shot wins open"
    assert "golf" not in related(pool["nvidia"])
    pool["golf"]["title"] = "Golf star invests in Nvidia chip"
    assert "golf" in related(pool["nvidia"])


def test_rare_words_weigh_more(pool):
    idf = recommender.idf_table(list(pool.values()))
    assert idf["nintendo"] > idf["nvidia"]  # 1 article against 3


def test_same_story_is_shown_once(pool):
    copy = {**pool["amd"], "id": "copy", "title": "AMD answers Nvidia with a cheaper chip - CNBC"}
    aggregator._memory_cache["finance"].articles.append(copy)
    assert len(related(pool["nvidia"])) == 2


def test_for_you_puts_matching_topic_then_category_first(pool):
    ranked = for_you(pool["nba"])
    assert ranked[:2] == ["nba2", "golf"] and "nba" not in ranked


def test_keywords_reach_into_other_categories(pool):
    ranked = for_you(pool["nvidia"])
    assert ranked.index("stock") < ranked.index("food")


def test_category_still_counts_after_a_lot_of_reading(pool):
    many = [{**pool["nba"], "id": f"old{i}", "title": f"Lakers game {i} data"} for i in range(40)]
    assert set(for_you(*many)[:3]) == {"nba", "nba2", "golf"}


def test_bookmarks_shape_the_feed(pool):
    assert for_you(bookmarks=[pool["nvidia"]])[:2] == ["amd", "game"]


def test_recent_reads_count_more(pool):
    old = [{**pool["nba"], "id": f"n{i}"} for i in range(2)] + [{**pool["food"], "id": f"f{i}"} for i in range(40)]
    ranked = for_you(*old, pool["nvidia"])  # two old basketball reads against one recent chip read
    assert ranked.index("amd") < ranked.index("nba2")
