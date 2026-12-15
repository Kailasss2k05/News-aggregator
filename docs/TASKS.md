# Build tasks (60 minutes) — tick as you go

| # | Min | Task | Verify |
|---|---|---|---|
| 0 | 0–5 | Create a **public** GitHub repo, push this skeleton. Copy `backend/.env.example` to `backend/.env`, add keys. Start MongoDB. | `git push` works; `GET /api/health` returns ok |
| 1 | 5–15 | `config.py`, `db.py`, `models.py`, `services/aggregator.py`, `routers/articles.py` GET (R4) | `/docs` → `/api/articles?category=tech` returns normalised articles (mock if no keys) |
| 2 | 15–28 | Frontend scaffold, `api.js`, `CategoryTabs`, `ArticleCard`, `Feed` with infinite scroll (R1, R2) | Scroll loads more; tabs switch; tabs stay sticky |
| 3 | 28–36 | `ReadingModal` + users router (bookmarks, history) + Saved/History views (R3, R5) | Bookmark survives reload and server restart |
| 4 | 36–44 | `services/summarizer.py` + summarize endpoint + card expansion (R6) | 3 bullets; works with and without GROQ_API_KEY |
| 5 | 44–52 | `routers/chat.py`, `services/assistant.py`, Ask-this-article in modal (R7), `NewsAssistant` widget (R8) | "show me sports news" switches tab; article Q&A answers |
| 6 | 52–57 | Test error paths: no keys, wrong category, empty search, Mongo down message. Fix bugs. | No crashes, friendly messages |
| 7 | 57–60 | README requirement table ✅, final commit and push, open repo link in incognito, **submit on Unstop** | Link public and complete |

Commit after every task.
