"""Chatbot features.

R7 - Ask-this-article: answer a question using only the article text
     (Groq; fallback = the sentence that best matches the question).
R8 - News Assistant: switch tab, keyword search, bookmark digest, today's history, help.
     1) Fast keyword rules handle clear commands ("show me sports news").
     2) Anything else goes to Groq, which classifies the intent and fixes typos.
     3) Offline (no Groq): treat the message's keywords as a search, else show help.
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from app import config, store
from app.services import aggregator, summarizer
from app.services.summarizer import STOPWORDS, article_text, words_of

log = logging.getLogger(__name__)

NOT_MENTIONED = "The article doesn't mention that."


# =====================================================================
# R7: Ask this article
# =====================================================================

QA_PROMPT = (
    "You answer questions about one news article. Use ONLY the article text below. "
    f'If the article does not contain the answer, reply exactly: "{NOT_MENTIONED}" '
    "Answer in 1-3 short sentences. No preamble.\n\nARTICLE:\n"
)


def groq_answer(article: dict, question: str) -> str | None:
    if not summarizer.groq_client:
        return None
    try:
        resp = summarizer.groq_client.chat.completions.create(
            model=config.GROQ_MODEL,
            temperature=0.1,
            messages=[
                {"role": "system", "content": QA_PROMPT + article_text(article)},
                {"role": "user", "content": question},
            ],
        )
        answer = resp.choices[0].message.content or ""
        # Some reasoning models wrap their thinking in <think>...</think>; drop it.
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
        return answer or None
    except Exception as e:
        log.warning("Groq Q&A failed: %s", type(e).__name__)
        return None


def best_sentence(article: dict, question: str) -> str:
    """Fallback: return the article sentence sharing the most words with the question."""
    question_words = set(words_of(question)) - {"what", "who", "when", "where", "why", "how", "which"}
    # The title has no full stop, so treat it as its own sentence.
    body = " ".join(p for p in (article.get("description"), article.get("content")) if p)
    sentences = [article.get("title", "")] + re.split(r"(?<=[.!?])\s+", body)
    sentences = [s.strip() for s in sentences if len(s.split()) >= 4]

    best, best_score = None, 0
    for s in sentences:
        score = len(question_words & set(words_of(s)))
        if score > best_score:
            best, best_score = s, score
    return best if best else NOT_MENTIONED


def answer_question(article: dict, question: str) -> dict:
    answer = groq_answer(article, question)
    if answer:
        return {"answer": answer, "engine": "groq"}
    return {"answer": best_sentence(article, question), "engine": "extractive"}


# =====================================================================
# R8: News Assistant (intent rules)
# =====================================================================

# word in the message -> tab key
TAB_WORDS = {
    "tech": "tech", "technology": "tech",
    "finance": "finance", "business": "finance", "market": "finance", "markets": "finance",
    "global": "global", "world": "global",
    "sports": "sports", "sport": "sports",
}
TAB_LABEL = {"tech": "Tech", "finance": "Finance", "global": "Global", "sports": "Sports"}

# "find news about X", "search for X", "news about X", "find me articles on X" ...
SEARCH_PATTERN = re.compile(
    r"^(?:(?:find|search)(?: me)?(?: for)?(?: (?:news|articles|stories))?(?: (?:about|on|for))?|news (?:about|on))\s+(.+)$",
    re.IGNORECASE,
)

HELP_TEXT = (
    "I can help with:\n"
    '• "show me sports news" – switch to a category (tech, finance, global, sports)\n'
    '• "find news about AI" – search all articles by keyword\n'
    '• "summarize my bookmarks" – a quick digest of your saved articles\n'
    '• "what did I read today?" – your recent reading history'
)

DIGEST_LIMIT = 5


def handle_message(user_id: str, message: str) -> dict:
    original = re.sub(r"[?!.]+$", "", message.strip())  # drop trailing punctuation
    text = original.lower()
    words = set(re.findall(r"[a-z]+", text))

    # 1. keyword search (checked first so "find sports news about X" searches).
    #    Matched on the original text so the reply keeps the user's casing ("AI").
    match = SEARCH_PATTERN.match(original)
    if match:
        return search_intent(match.group(1).strip())

    # 2. bookmark digest
    if ("summarize" in words or "summarise" in words or "digest" in words) and (
        "bookmarks" in words or "bookmark" in words or "saved" in words
    ):
        return bookmark_digest(user_id)

    # 3. today's history
    if "what did i read" in text or "history" in words:
        return history_today(user_id)

    # 4. switch tab: a category word + "news"/"show"/"open"/"go", or just the category word
    if words & {"news", "show", "open", "go", "switch"} or text in TAB_WORDS:
        for word, tab in TAB_WORDS.items():
            if word in words:
                return switch_tab(tab)

    # 5. Not a clear command (free phrasing, typos): ask the LLM what the user meant.
    #    Offline, guess that it's a search using the message's own keywords.
    intent, value = llm_intent(message) or offline_guess(original)
    if intent == "switch_tab":
        return switch_tab(value)
    if intent == "search":
        return search_intent(value)
    if intent == "bookmark_digest":
        return bookmark_digest(user_id)
    if intent == "history_today":
        return history_today(user_id)
    return {"reply": HELP_TEXT}


def switch_tab(tab: str) -> dict:
    return {"reply": f"Switching to {TAB_LABEL[tab]} news.", "action": {"type": "switch_tab", "value": tab}}


# ---------- understanding free-form messages ----------

INTENT_PROMPT = """You route messages for a news app's assistant. Reply with JSON only: {"intent": "...", "value": "..."}
Intents:
- "switch_tab": the user wants a news category. value: one of "tech", "finance", "global", "sports".
- "search": the user wants news on a topic. value: 1-3 search keywords, spelling fixed, most important first (e.g. "RAM prices").
- "bookmark_digest": summarise their saved or bookmarked articles. value: "".
- "history_today": what they read today or their reading history. value: "".
- "help": greetings, questions about the app, or anything else. value: "".
"""

# Words that don't help a search ("is there any news related to ...").
FILLER = STOPWORDS | {
    "latest", "news", "article", "articles", "story", "stories", "find", "search", "show", "me", "any",
    "there", "related", "regarding", "please", "tell", "get", "give", "want", "know", "something",
    "anything", "what", "whats", "is", "are", "today", "recent",
}


def llm_intent(message: str) -> tuple[str, str] | None:
    """Ask Groq to classify the message. Returns (intent, value) or None."""
    if not summarizer.groq_client:
        return None
    try:
        resp = summarizer.groq_client.chat.completions.create(
            model=config.GROQ_MODEL,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": INTENT_PROMPT}, {"role": "user", "content": message}],
        )
        data = json.loads(resp.choices[0].message.content)
        intent, value = data.get("intent"), str(data.get("value") or "").strip()
        if intent == "switch_tab" and value in TAB_LABEL:
            return intent, value
        if intent == "search" and value:
            return intent, value
        if intent in {"bookmark_digest", "history_today", "help"}:
            return intent, ""
        log.warning("Groq returned an unknown intent: %s", intent)
    except Exception as e:
        log.warning("Groq intent failed: %s", type(e).__name__)
    return None


def offline_guess(message: str) -> tuple[str, str]:
    """Without an LLM: if articles match ALL of the message's keywords, treat it as a search.
    (Strict on purpose: matching any single word gives junk results for chit-chat.
    live=False: don't spend API quota just to find out what a message means.)"""
    keywords = [w for w in re.findall(r"[A-Za-z0-9']+", message) if w.lower() not in FILLER and len(w) > 1]
    if keywords and aggregator.search(" ".join(keywords), live=False):
        return "search", " ".join(keywords)
    return "help", ""


def search_intent(topic: str) -> dict:
    # Ignore filler like "the latest" so "find the latest news about AI" still works.
    keywords = [w for w in topic.split() if w.lower() not in FILLER]
    if not keywords:
        return {"reply": "What should I search for? Try: find news about climate"}
    query = " ".join(keywords)
    action = {"type": "search", "value": query}

    results = aggregator.search(query)[:6]
    if results:
        n = len(results)
        return {
            "reply": f'Here {"is" if n == 1 else "are"} {n} article{"" if n == 1 else "s"} about "{query}":',
            "action": action,
            "articles": results,
        }

    # Nothing matches every keyword: show the closest matches instead.
    closest = aggregator.search(query, match_all=False, live=False)[:6] if len(keywords) > 1 else []
    if closest:
        return {
            "reply": f'Nothing matches all of "{query}" right now. Here are the closest matches:',
            "action": action,
            "articles": closest,
        }
    return {"reply": f'I couldn\'t find any articles about "{query}". Try a different keyword.', "action": action}


def load_user(user_id: str) -> dict | None:
    """User document, or None if no store is usable."""
    try:
        return store.get_user(user_id)
    except store.StoreError as e:
        log.warning("User store read failed: %s", e)
        return None


def bookmark_digest(user_id: str) -> dict:
    user = load_user(user_id)
    if user is None:
        return {"reply": "I can't reach your saved articles right now. Please try again in a moment."}
    bookmarks = user.get("bookmarks", [])[:DIGEST_LIMIT]
    if not bookmarks:
        return {"reply": 'You have no bookmarks yet. Open an article and press "Bookmark" to save it.'}

    lines = []
    for article in bookmarks:
        bullets = summarizer.summarize(article, simulate_latency=False)["bullets"]
        lines.append(f"• {article['title']}\n  {bullets[0]}")

    total = len(user.get("bookmarks", []))
    header = f"Digest of your {len(bookmarks)} most recent bookmarks" if total > DIGEST_LIMIT else "Digest of your bookmarks"
    return {"reply": header + ":\n\n" + "\n\n".join(lines), "articles": bookmarks}


def history_today(user_id: str) -> dict:
    user = load_user(user_id)
    if user is None:
        return {"reply": "I can't reach your reading history right now. Please try again in a moment."}

    # "Today" = the last 24 hours, so it works whatever the user's time zone.
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    recent, seen = [], set()
    for entry in reversed(user.get("history", [])):  # newest first
        if entry["read_at"] >= since and entry["article"]["id"] not in seen:
            seen.add(entry["article"]["id"])
            recent.append(entry["article"])

    if not recent:
        return {"reply": 'You haven\'t added anything to your history today. Open an article and press "Add to History".'}
    noun = "article" if len(recent) == 1 else "articles"
    return {"reply": f"Today you read {len(recent)} {noun}:", "articles": recent}


# =====================================================================
# Extra: "60-second brief" - a short radio-style script read aloud by the browser
# =====================================================================

BRIEF_PROMPT = (
    "You are a friendly radio news anchor. Write a spoken news brief under 150 words: "
    "a one-line intro, then one short sentence per story, then a one-line sign-off. "
    "Use only the facts given. Plain text only, no markdown, no bullet symbols."
)
BRIEF_STORIES = 5


def make_brief(category: str) -> dict:
    stories = aggregator.get_pool(category)[:BRIEF_STORIES]
    label = TAB_LABEL[category]
    if not stories:
        return {"script": f"There are no {label} stories right now. Check back soon.", "engine": "extractive"}

    if summarizer.groq_client:
        try:
            listing = "\n".join(f"- {a['title']}: {a['description']}" for a in stories)
            resp = summarizer.groq_client.chat.completions.create(
                model=config.GROQ_MODEL,
                temperature=0.5,
                messages=[
                    {"role": "system", "content": BRIEF_PROMPT},
                    {"role": "user", "content": f"Category: {label}\nStories:\n{listing}"},
                ],
            )
            script = re.sub(r"<think>.*?</think>", "", resp.choices[0].message.content or "", flags=re.DOTALL).strip()
            if script:
                return {"script": script, "engine": "groq"}
        except Exception as e:
            log.warning("Groq brief failed: %s", type(e).__name__)

    # Fallback: stitch together the first summary sentence of each story.
    lines = [summarizer.extractive_summary(a)[0] for a in stories]
    script = f"Here's your {label} brief. " + " ".join(lines) + " That's your brief. Thanks for listening."
    return {"script": script, "engine": "extractive"}
