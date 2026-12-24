# 📰 News Aggregator — Quantiphi Vibe Coding Assessment

[![CI](https://github.com/Kailasss2k05/News-aggregator/actions/workflows/ci.yml/badge.svg)](https://github.com/Kailasss2k05/News-aggregator/actions/workflows/ci.yml)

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

### v1.1 (after the assessment)
| Area | What changed |
|---|---|
| ✦ For You | Personalised feed ranked from your history and bookmarks (IDF-weighted keyword overlap + category preference, no ML library) |
| More like this | Related articles at the bottom of the reading modal |
| Search | Header search bar (press `/`), searches every category **and** the NewsAPI / GNews search endpoints when keys are set |
| Works without MongoDB | If Mongo doesn't answer at startup, bookmarks, history and summaries are kept in a local JSON file. If Mongo fails later, the app says so (503) instead of showing empty lists, and a circuit breaker avoids a 2 s wait on every request |
| Faster, sturdier feed | Providers fetched in parallel (GNews paced to its free limit of 1 request/second), one fetch per cold category (lock), the last real headlines kept when providers fail |
| UI | Dark mode, skeleton loading, ☆ bookmark on every card (instant, rolls back on error), Share / copy link, Clear history, back-to-top, URL-based views (`#/sports`, `#/search?q=ai`) so the back button works |
| Quality | 81 pytest tests (offline: providers, Groq and Mongo faked), including outage and concurrency tests, ruff + oxlint, GitHub Actions CI |
| Deployable | No hard-coded backend URL: Vite dev proxy locally, `VITE_API_URL` for a production build |

Tested end to end with real NewsAPI, GNews and Groq keys and a real MongoDB, as well as with no keys and no database.

## Architecture
```
React (Vite) ──► FastAPI ──► NewsAPI / GNews (parallel, normalised, deduped, cached)
                    ├──► Groq LLM (summaries, article Q&A, brief) — extractive fallback
                    ├──► recommender (For You, More like this)
                    └──► store ──► MongoDB (users, articles_cache, summaries)
                                └─► or a local JSON file (chosen once, at startup)
```
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Requirements: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)

## Project structure
```
backend/
  app/
    main.py              FastAPI app, CORS, /api/health
    config.py            settings from .env
    db.py                Mongo client, startup choice of storage, circuit breaker
    store.py             bookmarks, history, summaries (Mongo or local JSON file)
    models.py            Pydantic models (Article, Summary, ...)
    routers/             articles, users (bookmarks, history, For You), chat
    services/            aggregator, summarizer, assistant, recommender
    data/mock_articles.json
  tests/                 pytest, all offline
frontend/src/
  App.jsx                views, search box, bookmarks state
  api.js                 every backend call
  hooks.js               view in the URL hash, light/dark theme
  components/            Feed, ArticleCard, ReadingModal, HistoryView, NewsAssistant, BriefPlayer, CategoryTabs
docs/                    requirements, architecture, task plan
```

## Run locally
**You need:** Python 3.10+, Node.js 20.19+ or 22.12+ (required by Vite 8). Optional: MongoDB 4.2+ (local or a free Atlas cluster) and API keys. Without them the app still runs, with sample articles.

Use two terminals.

**Terminal 1: backend**
```bash
cd backend
python -m venv venv
venv\Scripts\activate               # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env              # Mac/Linux: cp .env.example .env
uvicorn app.main:app --reload --port 8000
```
API docs: http://localhost:8000/docs

**Terminal 2: frontend**
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173. Vite forwards `/api` to the backend on port 8000.

**Keys and MongoDB (optional):** put keys in `backend/.env` (see [Environment variables](#environment-variables)) and restart the backend.
- **MongoDB:** used if it answers when the backend starts. Otherwise bookmarks, history and summaries go to `backend/local_store.json` until the next restart, which is fine for a demo. For a real deployment set `STORAGE=mongo`, because the file only works for a single server process and its data is not copied into Mongo later.

### Troubleshooting
| Problem | Fix |
|---|---|
| "Cannot reach the server" in the page | The backend isn't running in terminal 1, or isn't on port 8000 |
| Not sure which keys or storage are in use | Open http://localhost:8000/api/health: it shows `sources`, `llm` and `storage` (`mongo` or `local-file`) |
| Started MongoDB after the backend | Restart the backend; storage is chosen once, at startup |
| Only 16 sample articles | No news keys in `backend/.env`, or the backend wasn't restarted after adding them |
| Bookmarks gone after switching browser | Users are anonymous per browser (an id in localStorage); there are no accounts |

### Tests
```bash
cd backend
pip install -r requirements-dev.txt
pytest -q          # 81 tests, no network, no Mongo needed
ruff check .

cd ../frontend
npm run lint
npm run build
```
CI runs the same on every push (`.github/workflows/ci.yml`), plus the tests against a real MongoDB 7.

### Production build
```bash
cd frontend
VITE_API_URL=https://your-backend.example.com/api npm run build   # static files in dist/
# Windows PowerShell: $env:VITE_API_URL="https://your-backend.example.com/api"; npm run build
```
Set `FRONTEND_ORIGIN` on the backend to the site's origin (comma-separate several).

## Environment variables
| Variable | Purpose | Without it |
|---|---|---|
| `MONGODB_URI` | MongoDB connection (version 4.2 or newer) | Tries `mongodb://localhost:27017`, else the local file |
| `STORAGE` | `auto` (Mongo if it answers at startup, else the file), `mongo` or `file` | `auto` |
| `NEWSAPI_KEY` | NewsAPI source | Source skipped |
| `GNEWS_API_KEY` | GNews source | Source skipped |
| `GROQ_API_KEY` | LLM summaries and chat (model `qwen/qwen3.8-27b`, set via `GROQ_MODEL`) | Extractive (simulated) summariser, sentence-match Q&A, rule-only assistant |
| `FRONTEND_ORIGIN` | Allowed CORS origins, comma-separated | Defaults to `http://localhost:5173,http://127.0.0.1:5173` |
| `LOCAL_STORE_FILE` | Path of the local file | `backend/local_store.json` |
| `SIMULATE_LATENCY` | `0` skips the 0.8 s delay of the offline summariser | Delay on |
| `VITE_API_URL` (frontend) | Backend URL for a production build | `/api` (Vite proxy) |

With no news keys the app uses `backend/app/data/mock_articles.json`, so it always runs.

## Design decisions
- **Unified Article model:** the frontend never sees provider-specific schemas.
- **Cache-first aggregation:** each category's merged pool is cached in Mongo for 15 minutes to respect free-tier rate limits; pagination is served from the pool.
- **Graceful degradation:** every external call has a timeout and a fallback.
- **Anonymous users:** a UUID in localStorage identifies the reader (no login, per scope).
- **Two-layer cache:** in-memory in front of Mongo, so infinite scroll never waits on the database.
- **News Assistant = rules first, LLM second:** clear commands ("show me sports news") are matched instantly by keyword rules; free-form or misspelt messages go to Groq for intent classification; offline it falls back to a strict keyword search or help.
- **Summaries always have exactly 3 bullets:** the LLM output is validated; the extractive fallback scores sentences by word frequency and pads from title/source if the free-tier text is too short.
- **One storage backend per run:** the app picks Mongo or the local file once, at startup. Switching between them while running looked helpful but was worse: after one failed Mongo call a user's bookmarks seemed to vanish, and changes made during the outage were lost. Now an outage gives a clear error and no data is lost.
- **Circuit breaker for Mongo:** when no Mongo server is found, calls fail immediately instead of each waiting 2 s. Every 30 s one request tries again. Requests already running when Mongo goes down still wait up to 2 s.
- **Two thread pools:** building a category waits for HTTP calls. With one shared pool, two overlapping requests could take every thread and wait for each other forever (a deadlock), so category builds and HTTP calls have separate pools.
- **Fallback order for the feed:** memory → fresh Mongo cache → live providers → last real headlines (memory, then Mongo) → mock data. After a failure the providers are tried again in 2 minutes, not 15.
- **Search trusts the providers:** NewsAPI and GNews search the full article but send only a short piece of it, so results are kept even when the words aren't visible. Those rank below visible matches.
- **Recommendations without ML:** each article is a bag of title/description keywords; rare words weigh more (IDF); publisher names and stock news phrases are ignored. For You = keyword match with what you read (recent reads count more, bookmarks double) plus your category mix. More like this needs one shared keyword in the same category, or two across categories, and shows nothing if there is no good match. With no history it shows the newest stories from every category.

## How I used AI
- Planned requirements, architecture and API contract first (see `docs/`), then used Claude Code to implement one task at a time.
- Reviewed every change, ran it, and fixed issues found in testing, for example:
  - keyword search matched substrings ("AI" matched "said") → switched to whole-word matching;
  - every request waited 2 s when Mongo was down → added an in-memory cache layer;
  - the planned Groq model (`llama-3.1-8b-instant`) was no longer available → tested alternatives and switched to `qwen/qwen3.8-27b`;
  - extractive summaries sometimes had 2 bullets or cut-off "..." sentences → fixed and checked on all 228 live articles;
  - the assistant showed help for misspelt questions → added LLM intent classification with an offline fallback.
- Tested error paths with no API keys and MongoDB down at the same time: no crashes, friendly messages everywhere.

- **v1.1:** after the assessment, I used Claude to review the whole project and implement the improvements listed above, then checked each one with the test suite and a browser walkthrough. Two more reviews followed, and each bug they found was reproduced, fixed and covered by a test:
  - a second, independent AI review: a thread-pool deadlock that could hang the server, bookmarks that seemed to vanish during a Mongo outage, and search results that were thrown away;
  - GitHub Copilot's pull request review: a bookmark could be lost if the connection dropped between two database updates (now one atomic update), one damaged record in the local file gave a 500 error, a double click could save the same history entry twice, and a slow first load could bring back a bookmark the user had just removed.
- Finally tested by hand with real API keys and MongoDB.

## Limitations and next steps
- Free news APIs truncate article content; the modal links to the full article.
- The anonymous UUID is per browser; there are no accounts, so bookmarks don't follow you across devices.
- Data in the local file is not copied into Mongo if you switch later.
- MongoDB 4.2 or newer is needed (bookmark and history updates use update pipelines).
- The For You ranking changes as you read, so an article can be skipped while you scroll; reloading shows it.
- Next: user accounts, Docker / Cloud Run deployment with MongoDB Atlas, streaming LLM answers.
