# 📰 News Aggregator — Quantiphi Vibe Coding Assessment

A personalised news platform that aggregates articles from **NewsAPI** and **GNews** into one clean, infinite-scroll reading feed, with bookmarks and history stored in **MongoDB**, an **AI summarisation engine** (Groq LLM) and two chatbot features.

## Requirement status
| ID | Requirement | Status |
|---|---|---|
| R1 | Infinite scroll feed (thumbnail, headline, source, timestamp) | ✅ |
| R2 | Sticky category tabs: Tech, Finance, Global, Sports | ✅ |
| R3 | Reading mode modal with Bookmark / Add to History | ✅ |
| R4 | Aggregation pipeline: NewsAPI + GNews → unified Article model | ✅ |
| R5 | MongoDB persistence of bookmarks and history | ✅ |
| R6 | Summarize button → 3-bullet AI summary (Groq, simulated fallback) | ✅ |
| R7 | Extra: Ask-this-article chat | ✅ |
| R8 | Extra: News Assistant chatbot (natural-language commands) | ✅ |
| ⭐ | Bonus: "▶ 60-second brief" – Groq writes a radio-style script of the top 5 stories, read aloud with the browser's Web Speech API (offline fallback: first summary line of each story) | ✅ |

## Architecture
```
React (Vite) ──► FastAPI ──► NewsAPI / GNews (normalised, deduped, cached)
                    ├──► Groq LLM (summaries, article Q&A) — extractive fallback
                    └──► MongoDB (users, articles_cache, summaries)
```
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Requirements: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)

## Run locally
```bash
# backend
cd backend
python -m venv venv && venv\Scripts\activate      # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                               # add keys (all optional)
uvicorn app.main:app --reload --port 8000          # API docs: http://localhost:8000/docs

# frontend
cd frontend
npm install
npm run dev                                         # http://localhost:5173
```
MongoDB must be reachable via `MONGODB_URI` (local `mongodb://localhost:27017` or a free MongoDB Atlas cluster). Without it the feed, summaries and chat still work; only bookmarks/history are unavailable.

## Environment variables
| Variable | Purpose | Without it |
|---|---|---|
| `MONGODB_URI` | MongoDB connection | Bookmarks/history unavailable |
| `NEWSAPI_KEY` | NewsAPI source | Source skipped |
| `GNEWS_API_KEY` | GNews source | Source skipped |
| `GROQ_API_KEY` | LLM summaries and chat (model `qwen/qwen3.8-27b`, set via `GROQ_MODEL`) | Extractive (simulated) summariser, sentence-match Q&A, rule-only assistant |

With no news keys the app uses `backend/app/data/mock_articles.json`, so it always runs.

## Design decisions
- **Unified Article model:** the frontend never sees provider-specific schemas.
- **Cache-first aggregation:** each category's merged pool is cached in Mongo for 15 minutes to respect free-tier rate limits; pagination is served from the pool.
- **Graceful degradation:** every external call has a timeout and a fallback.
- **Anonymous users:** a UUID in localStorage identifies the reader (no login, per scope).
- **Two-layer cache:** in-memory in front of Mongo, so infinite scroll never waits on the database.
- **News Assistant = rules first, LLM second:** clear commands ("show me sports news") are matched instantly by keyword rules; free-form or misspelt messages go to Groq for intent classification; offline it falls back to a strict keyword search or help.
- **Summaries always have exactly 3 bullets:** the LLM output is validated; the extractive fallback scores sentences by word frequency and pads from title/source if the free-tier text is too short.

## How I used AI
- Planned requirements, architecture and API contract first (see `docs/`), then used Claude Code to implement one task at a time.
- Reviewed every change, ran it, and fixed issues found in testing, for example:
  - keyword search matched substrings ("AI" matched "said") → switched to whole-word matching;
  - every request waited 2 s when Mongo was down → added an in-memory cache layer;
  - the planned Groq model (`llama-3.1-8b-instant`) was no longer available → tested alternatives and switched to `qwen/qwen3.8-27b`;
  - extractive summaries sometimes had 2 bullets or cut-off "..." sentences → fixed and checked on all 228 live articles;
  - the assistant showed help for misspelt questions → added LLM intent classification with an offline fallback.
- Tested error paths with no API keys and MongoDB down at the same time: no crashes, friendly messages everywhere.

## Limitations and next steps
- Free news APIs truncate article content; the modal links to the full article.
- Next: user accounts, personalised "For You" ranking from history, deployment on Cloud Run with MongoDB Atlas.
