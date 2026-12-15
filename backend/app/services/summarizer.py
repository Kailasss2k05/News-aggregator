"""Summarization Engine (R6): exactly 3 bullet points per article.

1. Return a cached summary from Mongo if we have one.
2. Ask Groq (LLM) for JSON {"bullets": [3 strings]}.
3. If there's no key, the call fails, or the output is bad -> simulated latency
   + extractive summary (top 3 sentences by word-frequency score).
"""
import json
import logging
import re
import time
from collections import Counter
from datetime import datetime, timezone

from groq import Groq

from app import config, db

log = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Summarise the news article in exactly 3 short bullet points. "
    "Use only facts in the text. "
    'Return JSON {"bullets": [..3 strings..]}.'
)

# Common words that shouldn't count towards a sentence's importance.
STOPWORDS = set(
    "a an the and or but if of to in on at by for with from as is are was were be been being "
    "it its this that these those he she they we you i his her their our your them him "
    "has have had do does did will would can could should may might not no so than then "
    "there here about into over after before also just more most said says new".split()
)

groq_client = Groq(api_key=config.GROQ_API_KEY, timeout=15) if config.GROQ_API_KEY else None


# ---------- helpers ----------

def article_text(article: dict) -> str:
    return " ".join(p for p in (article.get("title"), article.get("description"), article.get("content")) if p)


def clean_bullet(text: str) -> str:
    """Strip list markers like '- ', '* ', '1. ' the model sometimes adds."""
    return re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", str(text)).strip()


def words_of(sentence: str) -> list[str]:
    """Lower-case words without stopwords."""
    return [w for w in re.findall(r"[a-z0-9']+", sentence.lower()) if w not in STOPWORDS]


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.replace("\n", " "))
    # Keep complete sentences with some substance. Truncated API text ends
    # mid-sentence, often with "..." or "…", so drop those.
    return [
        p.strip() for p in parts
        if len(p.split()) >= 4
        and p.strip()[-1:] in ".!?\"'’”"
        and not p.strip().endswith(("...", "…"))
    ]


# ---------- engines ----------

def groq_summary(article: dict) -> list[str] | None:
    """Return 3 bullets from the LLM, or None if anything goes wrong."""
    if not groq_client:
        return None
    try:
        resp = groq_client.chat.completions.create(
            model=config.GROQ_MODEL,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": article_text(article)},
            ],
        )
        bullets = json.loads(resp.choices[0].message.content).get("bullets")
        if isinstance(bullets, list):
            bullets = [clean_bullet(b) for b in bullets if str(b).strip()]
            if len(bullets) == 3:
                return bullets
        log.warning("Groq returned an unexpected shape; using fallback")
    except Exception as e:
        log.warning("Groq summary failed: %s", type(e).__name__)
    return None


def extractive_summary(article: dict) -> list[str]:
    """Pick the 3 most 'important' sentences, kept in their original order.

    A sentence's score = average frequency (across the whole article) of its
    non-stopword words, so sentences about the article's main topic win.
    """
    body = " ".join(p for p in (article.get("description"), article.get("content")) if p)
    sentences = list(dict.fromkeys(split_sentences(body)))  # dedupe, keep order

    freq = Counter(w for s in sentences for w in words_of(s))

    def score(s: str) -> float:
        words = words_of(s)
        return sum(freq[w] for w in words) / len(words) if words else 0

    top = sorted(sentences, key=score, reverse=True)[:3]
    bullets = [s for s in sentences if s in top]  # back to original order

    # Free API plans give very short text, so pad to exactly 3 bullets.
    fillers = [
        article.get("title", ""),
        article.get("description", ""),
        f"Reported by {article.get('source') or 'the publisher'}.",
        f"Filed under {article.get('category') or 'general'} news.",
        "Open the full article for more details.",
    ]
    for filler in fillers:
        if len(bullets) >= 3:
            break
        filler = (filler or "").strip()
        if not filler or filler.endswith(("...", "…")):  # skip empty or cut-off text
            continue
        if not any(filler in b or b in filler for b in bullets):
            bullets.append(filler)
    return bullets[:3]


# ---------- main entry ----------

def summarize(article: dict, simulate_latency: bool = True) -> dict:
    """simulate_latency=False is used by the bookmark digest, which summarises several at once."""
    article_id = article["id"]

    try:
        cached = db.summaries.find_one({"_id": article_id})
        if cached:
            return {"bullets": cached["bullets"], "engine": cached["engine"]}
    except Exception as e:
        log.warning("Summary cache read failed: %s", type(e).__name__)

    bullets = groq_summary(article)
    engine = "groq"
    if bullets is None:
        if simulate_latency:
            time.sleep(0.8)  # simulated "AI request" latency so the UI behaves the same
        bullets = extractive_summary(article)
        engine = "extractive"
    else:
        # Only cache LLM results: the extractive one is instant to recompute,
        # and this way adding a Groq key later upgrades old summaries.
        try:
            db.summaries.replace_one(
                {"_id": article_id},
                {"_id": article_id, "bullets": bullets, "engine": engine,
                 "created_at": datetime.now(timezone.utc)},
                upsert=True,
            )
        except Exception as e:
            log.warning("Summary cache write failed: %s", type(e).__name__)

    return {"bullets": bullets, "engine": engine}
