# CLAUDE.md — News Aggregator (Quantiphi Vibe Coding Assessment)

> **Status:** the 60-minute assessment is finished. v1.1 added a store layer (Mongo or a local JSON file, chosen at startup), parallel fetching, live search, For You / related, dark mode and a pytest suite. The assessment-only rules below ("no tests", "no extras") no longer apply; keep the code simple and explainable, and add tests for new backend behaviour.

## Context
- Time limit: **60 minutes total**. Build a working MVP that meets every requirement in `docs/REQUIREMENTS.md`.
- Priority order is fixed: R1–R6 (mandatory) → R7–R8 (extra chatbot features) → polish. No extras beyond these.
- The developer (Kailas) must be able to explain every file in a technical interview afterwards. Prefer simple, readable code over clever code.

## Stack
- **Backend:** Python 3.10+, FastAPI, Uvicorn, pymongo (sync), requests, python-dotenv, groq SDK.
- **Database:** MongoDB (`MONGODB_URI`, default `mongodb://localhost:27017`, db `news_aggregator`).
- **News sources:** NewsAPI (`NEWSAPI_KEY`) and GNews (`GNEWS_API_KEY`). Use whichever keys exist; if none or both fail, use `backend/app/data/mock_articles.json`.
- **LLM:** Groq (`GROQ_API_KEY`, model `qwen/qwen3.8-27b`). If no key or the call fails, fall back to the extractive summariser in `services/summarizer.py`.
- **Frontend:** React 19 + Vite (JavaScript, not TypeScript), plain CSS (one `App.css`). No UI library needed.

## Folder structure
```
news-aggregator/
├── CLAUDE.md
├── README.md
├── .gitignore
├── docs/
│   ├── REQUIREMENTS.md     # R1–R8 with acceptance criteria (source of truth)
│   ├── ARCHITECTURE.md     # data model, Mongo schema, API contract, flows
│   └── TASKS.md            # ordered build checklist with time boxes
├── backend/
│   ├── requirements.txt
│   ├── .env.example
│   └── app/
│       ├── main.py          # FastAPI app, CORS, router registration, /api/health
│       ├── config.py        # reads .env
│       ├── db.py            # Mongo client, collections, startup choice, circuit breaker
│       ├── store.py         # bookmarks, history, summaries: Mongo or local JSON file
│       ├── models.py        # Pydantic models (Article, ChatRequest, ...)
│       ├── routers/
│       │   ├── articles.py  # GET /api/articles, POST /api/articles/{id}/summarize
│       │   ├── users.py     # bookmarks + history
│       │   └── chat.py      # R7 ask-article, R8 news assistant
│       ├── services/
│       │   ├── aggregator.py  # fetch NewsAPI + GNews, normalise, dedupe, cache, paginate
│       │   ├── summarizer.py  # Groq summary + extractive fallback
│       │   ├── assistant.py   # intent rules for the News Assistant
│       │   └── recommender.py # For You + More like this
│       └── data/mock_articles.json
│   └── tests/               # pytest: api, aggregator, storage, recommender (all offline)
└── frontend/               # created with: npm create vite@latest frontend -- --template react
    └── src/
        ├── api.js           # all fetch calls in one place (BASE = VITE_API_URL or /api)
        ├── hooks.js         # view in the URL hash, light/dark theme
        ├── App.jsx          # tabs + view switching (Feed / Saved / History)
        ├── App.css
        └── components/
            ├── CategoryTabs.jsx
            ├── ArticleCard.jsx     # thumbnail, headline, source tag, time, Summarize button
            ├── Feed.jsx            # infinite scroll with IntersectionObserver
            ├── ReadingModal.jsx    # body + Bookmark + Add to History + Ask-this-article chat
            └── NewsAssistant.jsx   # floating chatbot (R8)
```

## Commands
- Backend: `cd backend && python -m venv venv && venv\Scripts\activate && pip install -r requirements.txt && uvicorn app.main:app --reload --port 8000`
- Frontend: `cd frontend && npm install && npm run dev` (http://localhost:5173)
- API docs: http://localhost:8000/docs
- Tests: `cd backend && pip install -r requirements-dev.txt && pytest -q && ruff check .`; frontend: `npm run lint && npm run build`

## Rules for the AI assistant
1. Read `docs/REQUIREMENTS.md` and `docs/ARCHITECTURE.md` before writing code. Follow the API contract exactly.
2. Build **one task from `docs/TASKS.md` at a time**. After each, tell me how to run/verify it, then stop.
3. Keep it minimal: no auth, no Docker, no Redis, no TypeScript, no state libraries, no CSS frameworks.
4. Every external call (NewsAPI, GNews, Groq, Mongo) has a timeout, try/except and a fallback. The app must never crash in a demo.
5. Never hard-code secrets. Read them from `.env` via `config.py`. Never print keys.
6. Use the unified `Article` model everywhere. The frontend never sees raw provider schemas.
7. Frontend: every data view handles loading, error and empty states.
8. After each working task, suggest a short commit message (`feat: ...`, `fix: ...`).
9. Do not edit `docs/REQUIREMENTS.md` unless asked.
