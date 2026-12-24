<div align="center">

# 📰 News Aggregator

### 🗞️ Top stories from NewsAPI and GNews in one calm, infinite feed, with AI summaries, a news assistant and a personal For You page

<img src="https://skillicons.dev/icons?i=python,fastapi,react,vite,mongodb,js,css,githubactions" />

<br/>

[![CI](https://github.com/Kailasss2k05/News-aggregator/actions/workflows/ci.yml/badge.svg)](https://github.com/Kailasss2k05/News-aggregator/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![MongoDB](https://img.shields.io/badge/MongoDB-4.2+-47A248?logo=mongodb&logoColor=white)
![Groq](https://img.shields.io/badge/Groq-LLM-F55036)
![Tests](https://img.shields.io/badge/tests-81-brightgreen)

[**🏗️ Architecture**](docs/ARCHITECTURE.md) &nbsp;·&nbsp;
[**🚀 Getting started**](#-getting-started) &nbsp;·&nbsp;
[**🔗 API**](#-api)

</div>

---

## 📑 Table of Contents

1. 📌 [Overview](#-overview)
2. ✨ [Key Features](#-key-features)
3. 🧰 [Tech Stack](#-tech-stack)
4. 🏗️ [Architecture](#%EF%B8%8F-architecture)
5. ⚙️ [How It Works](#%EF%B8%8F-how-it-works)
6. 🔗 [API](#-api)
7. 📁 [Project Structure](#-project-structure)
8. 🚀 [Getting Started](#-getting-started)
9. 🔧 [Configuration](#-configuration)
10. 🧪 [Testing](#-testing)
11. 🛠️ [Troubleshooting](#%EF%B8%8F-troubleshooting)
12. 🚧 [Limitations](#-limitations)

---

## 📌 Overview

**News Aggregator** pulls headlines from **NewsAPI** and **GNews**, merges them into one clean article format and shows them as an infinite-scroll feed in four categories: Tech, Finance, Global and Sports.

- 🧠 **Summarize** any article into exactly 3 bullet points with a Groq LLM
- 💬 **Ask about an article**, answered only from that article's text
- 🤖 **News Assistant** that understands plain requests like *"show me sports news"* or *"summarize my bookmarks"*
- ✦ **For You** page ranked from what you read and save
- 🔖 **Bookmarks and history** saved in MongoDB, with no sign-up
- 📻 **60-second brief**: a short spoken round-up of the top stories in a category

> No keys? It still runs: with no news keys it uses built-in sample articles, with no Groq key it uses an offline summariser, and with no MongoDB it saves to a local file.

---

## ✨ Key Features

| 🚀 Feature | 📰 Feed | 📖 Reading mode | 🤖 Assistant | ⚙️ Backend |
|---|:---:|:---:|:---:|:---:|
| Infinite scroll with category tabs | ✓ | | | ✓ |
| Keyword search (press `/`) | ✓ | | ✓ | ✓ |
| 3-bullet AI summary | ✓ | | ✓ | ✓ |
| Ask about this article | | ✓ | | ✓ |
| Bookmarks and reading history | ✓ | ✓ | ✓ | ✓ |
| For You and "More like this" | ✓ | ✓ | | ✓ |
| Share / copy link | | ✓ | | |
| 60-second spoken brief | ✓ | | | ✓ |
| Dark mode | ✓ | ✓ | ✓ | |
| Works with no keys and no database | ✓ | ✓ | ✓ | ✓ |

---

## 🧰 Tech Stack

### ⚙️ Backend
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?logo=pydantic&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-47A248?logo=mongodb&logoColor=white)

### 🧠 AI and news sources
![Groq](https://img.shields.io/badge/Groq-qwen3.8--27b-F55036)
![NewsAPI](https://img.shields.io/badge/NewsAPI-headlines%20%2B%20search-1E88E5)
![GNews](https://img.shields.io/badge/GNews-headlines%20%2B%20search-5E35B1)

### 🎨 Frontend
![React](https://img.shields.io/badge/React-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-646CFF?logo=vite&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black)
![CSS](https://img.shields.io/badge/CSS-1572B6)

### 🧪 Testing and CI
![pytest](https://img.shields.io/badge/pytest-0A9EDC?logo=pytest&logoColor=white)
![Ruff](https://img.shields.io/badge/Ruff-D7FF64?logo=ruff&logoColor=black)
![oxlint](https://img.shields.io/badge/oxlint-1F2937)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

---

## 🏗️ Architecture

```
React (Vite) ──► FastAPI ──► NewsAPI / GNews (parallel, normalised, deduped, cached)
                    ├──► Groq LLM (summaries, article Q&A, brief) — offline fallback
                    ├──► recommender (For You, More like this)
                    └──► store ──► MongoDB (users, articles_cache, summaries)
                                └─► or a local JSON file (chosen once, at startup)
```

More detail, including the data model and every flow: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## ⚙️ How It Works

### 🔹 1. Aggregation (`services/aggregator.py`)
- 🔄 Calls NewsAPI and GNews **in parallel**, maps both into one `Article` model, removes duplicates and sorts newest first
- 💾 Caches each category for 15 minutes (in memory, and in MongoDB when available) to stay within free API limits
- 🛟 If the providers fail it keeps the last real headlines, tries again in 2 minutes, and only then falls back to sample articles
- ⏱️ GNews calls are spaced to its free limit of 1 request per second
- 🔍 Search checks every category **and** the providers' own search, matching whole words so "AI" doesn't match "said"

### 🔹 2. AI summaries and chat (`services/summarizer.py`, `routers/chat.py`)
- 🧠 Groq returns exactly 3 bullets; the output is checked, and anything else falls back to an offline summariser
- 💬 Article questions are answered only from that article's text
- 📻 The brief is written by Groq and read aloud with the browser's speech synthesis

### 🔹 3. News Assistant (`services/assistant.py`)
- ⚡ Clear commands are matched by keyword rules, instantly
- 🧠 Free-form or misspelt messages go to Groq to work out what you meant
- 🔁 Offline it falls back to a strict keyword search, or shows help

### 🔹 4. For You and "More like this" (`services/recommender.py`)
- 🏷️ Each article becomes a set of keywords from its title and description; rare words count more (IDF), publisher names and stock news phrases are ignored
- ✦ **For You** = keyword match with what you read and saved (recent reads count more, bookmarks double) + your mix of categories. With no history yet, it shows the newest stories from every category
- 🔗 **More like this** needs one shared keyword in the same category, or two across categories, and shows nothing when there's no good match

### 🔹 5. Storage (`store.py`, `db.py`)
- 👤 Readers are anonymous: a random id in the browser's localStorage
- 🗄️ MongoDB if it answers at startup, otherwise a local JSON file. The choice never changes while the server runs, so data can't jump between them
- ⚛️ Bookmark and history updates are single atomic operations, so a dropped connection can't half-save them
- 🔌 If MongoDB goes down later, a circuit breaker makes requests fail fast with a clear message instead of each waiting 2 seconds

---

## 🔗 API

Served by the backend at `http://localhost:8000`. Interactive docs: `http://localhost:8000/docs`.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Status: storage in use, news sources, LLM on/off |
| `GET` | `/api/articles?category=&page=&page_size=&q=` | One page of a category, or search results with `q` |
| `POST` | `/api/articles/{id}/summarize` | 3-bullet summary |
| `POST` | `/api/articles/{id}/related` | "More like this" |
| `GET` `POST` | `/api/users/{user_id}/bookmarks` | List or add bookmarks |
| `DELETE` | `/api/users/{user_id}/bookmarks/{article_id}` | Remove a bookmark |
| `GET` `POST` `DELETE` | `/api/users/{user_id}/history` | List, add to or clear reading history |
| `GET` | `/api/users/{user_id}/for-you` | Personalised feed |
| `POST` | `/api/chat/article` | Ask a question about one article |
| `POST` | `/api/chat/assistant` | News Assistant message |
| `POST` | `/api/chat/brief` | 60-second brief for a category |

---

## 📁 Project Structure

```
News-aggregator/
│
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, CORS, /api/health
│   │   ├── config.py            # Settings from .env
│   │   ├── db.py                # MongoDB client, storage choice, circuit breaker
│   │   ├── store.py             # Bookmarks, history, summaries (MongoDB or local file)
│   │   ├── models.py            # Pydantic models (Article, Summary, ...)
│   │   ├── routers/             # articles, users, chat
│   │   ├── services/            # aggregator, summarizer, assistant, recommender
│   │   └── data/mock_articles.json
│   ├── tests/                   # pytest, all offline
│   ├── requirements.txt
│   └── .env.example
│
├── frontend/src/
│   ├── App.jsx                  # Views, search box, bookmarks
│   ├── api.js                   # Every backend call
│   ├── hooks.js                 # View in the URL, light/dark theme
│   └── components/              # Feed, ArticleCard, ReadingModal, HistoryView,
│                                # NewsAssistant, BriefPlayer, CategoryTabs
│
├── docs/ARCHITECTURE.md         # Data model, flows, design notes
└── .github/workflows/ci.yml     # Lint and tests on every push
```

---

## 🚀 Getting Started

**Prerequisites:** Python 3.10+ and Node.js 20.19+ or 22.12+. Optional: MongoDB 4.2+ (local or a free Atlas cluster) and API keys.

```bash
git clone https://github.com/Kailasss2k05/News-aggregator.git
cd News-aggregator
```

### ⚙️ Terminal 1: backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate               # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env              # macOS/Linux: cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

### 🎨 Terminal 2: frontend

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. Vite forwards `/api` to the backend on port 8000.

### 🌍 Production build

```bash
cd frontend
VITE_API_URL=https://your-backend.example.com/api npm run build    # static files in dist/
# Windows PowerShell: $env:VITE_API_URL="https://your-backend.example.com/api"; npm run build
```

Set `FRONTEND_ORIGIN` on the backend to your site's address, and `STORAGE=mongo`.

---

## 🔧 Configuration

Put these in `backend/.env` and restart the backend. Every one is optional.

| Variable | Purpose | Without it |
|---|---|---|
| `NEWSAPI_KEY` | NewsAPI headlines and search | Source skipped |
| `GNEWS_API_KEY` | GNews headlines and search | Source skipped |
| `GROQ_API_KEY` | AI summaries, article Q&A, assistant, brief | Offline summariser and rule-based assistant |
| `GROQ_MODEL` | Groq model | `qwen/qwen3.8-27b` |
| `MONGODB_URI` | MongoDB connection | `mongodb://localhost:27017` |
| `STORAGE` | `auto` (MongoDB if it answers at startup, else the file), `mongo` or `file` | `auto` |
| `LOCAL_STORE_FILE` | Path of the local file | `backend/local_store.json` |
| `FRONTEND_ORIGIN` | Allowed frontend addresses, comma-separated | `http://localhost:5173,http://127.0.0.1:5173` |
| `SIMULATE_LATENCY` | `0` removes the 0.8 s delay of the offline summariser | Delay on |
| `VITE_API_URL` (frontend) | Backend address for a production build | `/api` |

> ⚠️ Use `STORAGE=mongo` for a real deployment. The local file is for one server process, and its data isn't copied into MongoDB later.

---

## 🧪 Testing

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q          # 81 tests, no network or MongoDB needed
ruff check .

cd ../frontend
npm run lint
npm run build
```

The tests fake the news providers, Groq and MongoDB, and include outage, damaged-file and concurrency cases. GitHub Actions runs everything on every push, and runs the tests a second time against a real MongoDB 7.

---

## 🛠️ Troubleshooting

- **"Cannot reach the server":** the backend isn't running, or isn't on port 8000.
- **Not sure which keys or storage are in use:** open `http://localhost:8000/api/health`. It shows `sources`, `llm` and `storage` (`mongo` or `local-file`).
- **Started MongoDB after the backend:** restart the backend. Storage is chosen once, at startup.
- **Only 16 sample articles:** there are no news keys in `backend/.env`, or the backend wasn't restarted after adding them.
- **Bookmarks missing in another browser:** readers are anonymous per browser. There are no accounts yet.
- **Search finds nothing for a recent story:** without news keys, search only covers the cached headlines.

---

## 🚧 Limitations

- ✂️ Free news APIs cut article text short, so the reading view links to the full article.
- 👤 No accounts: bookmarks and history stay with one browser.
- 🗄️ Data in the local file isn't copied into MongoDB if you switch later.
- 🔀 The For You ranking updates as you read, so an article can be skipped while you scroll; reloading shows it.
- 📦 MongoDB 4.2 or newer is needed.

---

<div align="center">

Made by **Kailas S S** · [GitHub](https://github.com/Kailasss2k05) · [LinkedIn](https://www.linkedin.com/in/kailas-s-s-a9aa3a378)

✨ All the news that matters, in one calm feed ✨

</div>
