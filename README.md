# 📰 News Aggregator — Quantiphi Vibe Coding Assessment

A personalised news platform that aggregates articles from **NewsAPI** and **GNews** into one clean, infinite-scroll reading feed, with bookmarks and history stored in **MongoDB**, an **AI summarisation engine** (Groq LLM) and two chatbot features.

## Requirement status
| ID | Requirement | Status |
|---|---|---|
| R1 | Infinite scroll feed (thumbnail, headline, source, timestamp) | ⬜ |
| R2 | Sticky category tabs: Tech, Finance, Global, Sports | ⬜ |
| R3 | Reading mode modal with Bookmark / Add to History | ⬜ |
| R4 | Aggregation pipeline: NewsAPI + GNews → unified Article model | ⬜ |
| R5 | MongoDB persistence of bookmarks and history | ⬜ |
| R6 | Summarize button → 3-bullet AI summary (Groq, simulated fallback) | ⬜ |
| R7 | Extra: Ask-this-article chat | ⬜ |
| R8 | Extra: News Assistant chatbot (natural-language commands) | ⬜ |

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
MongoDB must be running (`MONGODB_URI`, default `mongodb://localhost:27017`).

## Environment variables
| Variable | Purpose | Without it |
|---|---|---|
| `MONGODB_URI` | MongoDB connection | Bookmarks/history unavailable |
| `NEWSAPI_KEY` | NewsAPI source | Source skipped |
| `GNEWS_API_KEY` | GNews source | Source skipped |
| `GROQ_API_KEY` | LLM summaries and chat | Extractive (simulated) summariser and rule-based answers |

With no news keys the app uses `backend/app/data/mock_articles.json`, so it always runs.

## Design decisions
- **Unified Article model:** the frontend never sees provider-specific schemas.
- **Cache-first aggregation:** each category's merged pool is cached in Mongo for 15 minutes to respect free-tier rate limits; pagination is served from the pool.
- **Graceful degradation:** every external call has a timeout and a fallback.
- **Anonymous users:** a UUID in localStorage identifies the reader (no login, per scope).

## How I used AI
- Planned requirements, architecture and API contract first (see `docs/`), then used Claude Code to implement one task at a time.
- Reviewed every change, ran it, and fixed issues such as: _(fill in: e.g. duplicate cards on fast scroll, CORS, truncated content)_.

## Limitations and next steps
- Free news APIs truncate article content; the modal links to the full article.
- Next: user accounts, personalised "For You" ranking from history, deployment on Cloud Run with MongoDB Atlas.
