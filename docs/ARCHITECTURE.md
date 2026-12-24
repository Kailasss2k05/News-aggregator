# Architecture — News Aggregator

```
React (Vite, :5173)
   │  fetch JSON (user_id from localStorage)
   ▼
FastAPI (:8000) ──► aggregator ──► NewsAPI  ┐
   │                    │      └─► GNews    ├─ normalise → dedupe → sort → cache
   │                    └─────────► mock_articles.json (fallback)
   ├──► summarizer ──► Groq LLM (fallback: extractive summary)
   ├──► assistant (intent rules) / ask-article (Groq, fallback: sentence match)
   ▼
MongoDB: users · articles_cache · summaries
```

## Unified Article model
```json
{
  "id": "sha1(url) first 16 chars",
  "title": "string",
  "description": "string",
  "content": "string",
  "url": "https://...",
  "image": "https://... or null",
  "source": "string",
  "category": "tech | finance | global | sports",
  "published_at": "ISO-8601 string"
}
```

## Category mapping
| UI tab | key | NewsAPI `category` | GNews `category` |
|---|---|---|---|
| Tech | tech | technology | technology |
| Finance | finance | business | business |
| Global | global | general | world |
| Sports | sports | sports | sports |

## Provider normalisation
- **NewsAPI** `GET https://newsapi.org/v2/top-headlines?country=us&category=..&pageSize=50&apiKey=..` → `articles[]`: `title, description, content, url, urlToImage→image, source.name→source, publishedAt→published_at`.
- **GNews** `GET https://gnews.io/api/v4/top-headlines?category=..&lang=en&max=10&apikey=..` → `articles[]`: `title, description, content, url, image, source.name→source, publishedAt→published_at`.
- Both free plans truncate `content` (e.g. "... [+1234 chars]"): strip that suffix and show a "Read full article" link.

## Aggregation and pagination
1. `get_pool(category)`: if `articles_cache` has a doc for the category newer than 15 min, use it.
2. Else fetch from every configured provider (timeout 8 s each, errors logged and skipped), normalise, merge, dedupe by `id`, sort by `published_at` desc, save to cache.
3. If the pool is empty → load `mock_articles.json` filtered by category.
4. Paginate the pool: `items = pool[(page-1)*page_size : page*page_size]`, `has_more = page*page_size < len(pool)`.
5. Keep a dict `id → article` (or store pool in Mongo) so summarize/chat can look up an article by id.

## MongoDB collections
```js
users:          { _id: "<user_id>", bookmarks: [Article], history: [{ article: Article, read_at: ISODate }] }
articles_cache: { _id: "<category>", articles: [Article], fetched_at: ISODate }
summaries:      { _id: "<article_id>", bullets: [str, str, str], engine: "groq" | "extractive", created_at: ISODate }
```
- Bookmark add: `update_one({_id}, {$addToSet: {bookmarks: article}}, upsert=True)`; remove: `$pull: {bookmarks: {id: article_id}}`.
- History add: `$push: {history: {$each: [entry], $slice: -50}}` (keep last 50), skip if the same article was added in the last minute.

## API contract
| Method | Path | Body / query | Response |
|---|---|---|---|
| GET | `/api/health` | – | `{status, mongo: bool, sources: [..], llm: bool}` |
| GET | `/api/articles` | `category`, `page=1`, `page_size=12`, optional `q` (keyword) | `{articles: [Article], page, has_more}` |
| POST | `/api/articles/{id}/summarize` | optional body `{article}` if id not cached | `{bullets: [3 strings], engine}` |
| GET | `/api/users/{user_id}/bookmarks` | – | `[Article]` |
| POST | `/api/users/{user_id}/bookmarks` | `Article` | `{ok: true}` |
| DELETE | `/api/users/{user_id}/bookmarks/{article_id}` | – | `{ok: true}` |
| GET | `/api/users/{user_id}/history` | – | `[{article, read_at}]` newest first |
| POST | `/api/users/{user_id}/history` | `Article` | `{ok: true}` |
| POST | `/api/chat/article` | `{article, question}` | `{answer, engine}` |
| POST | `/api/chat/assistant` | `{user_id, message}` | `{reply, action?: {type: "switch_tab" | "search", value}, articles?: [Article]}` |
| POST | `/api/chat/brief` | `{category}` | `{script, engine}` |
| GET | `/api/users/{user_id}/for-you` | `page`, `page_size` | `{articles, page, has_more}` (v1.1) |
| POST | `/api/articles/{id}/related` | optional `{article}`, `limit=4` | `{articles: [Article]}` (v1.1) |
| DELETE | `/api/users/{user_id}/history` | – | `{ok: true}` (v1.1) |

`/api/health` also reports `storage: "mongo" | "local-file"`. User ids must match `^[A-Za-z0-9_-]{1,64}$`.

## v1.1: storage, resilience and personalisation
- **`app/store.py`** is the only module that reads/writes users and summaries. Each call tries Mongo; if Mongo is down it uses a JSON file (`LOCAL_STORE_FILE`), written atomically under a lock.
- **Circuit breaker (`db.available()` / `db.mark_down()`):** after a Mongo error, Mongo is skipped for 30 s instead of waiting for the 2 s timeout each time.
- **Aggregator:** NewsAPI and GNews are fetched in parallel (thread pool); a lock per category means only one request rebuilds a cold pool. If providers return nothing, a stale Mongo cache is used before mock data. Search adds NewsAPI `/v2/everything` and GNews `/api/v4/search` results (cached 10 min), with a keyword-based category guess.
- **`services/recommender.py`:** keywords = title + description minus stopwords (2-letter words like "AI" kept). IDF weighting over the current pool. For You score = Σ profile weight × IDF over shared words / √(article keywords) + 2 × share of reading in that category; already-seen articles are excluded. Related = IDF-weighted overlap normalised by both lengths, threshold 0.15, one per title.

## Summarization flow (R6)
1. Return cached summary from `summaries` if present.
2. Text = title + description + content.
3. If `GROQ_API_KEY`: Groq chat completion, `response_format={"type": "json_object"}`, system prompt: *"Summarise the news article in exactly 3 short bullet points. Use only facts in the text. Return JSON {\"bullets\": [..3 strings..]}."*, temperature 0.2, timeout 15 s. Validate exactly 3 non-empty strings.
4. On missing key / error / bad output → `await asyncio.sleep(0.8)` (simulated latency) + extractive summary (top 3 sentences by word-frequency score, original order; pad from description if fewer).
5. Save to `summaries`, return `{bullets, engine}`.

## News Assistant intents (R8)
| Pattern (lower-case) | Action |
|---|---|
| contains tech/technology, finance/business/market, global/world, sports + "news"/"show" | `switch_tab` |
| starts with "find", "search", "news about" | `search` with remaining words → `/api/articles?q=` |
| "summarize my bookmarks" / "bookmark digest" | summarise each bookmark (max 5) → digest text |
| "what did i read" / "history" + "today" | list today's history titles |
| anything else | help message listing the commands |

## Frontend notes
- `user_id`: `localStorage.getItem("uid") || crypto.randomUUID()` saved once.
- Infinite scroll: a sentinel `<div ref>` at the end of the list; `IntersectionObserver` triggers `loadMore()` when visible and not already loading and `has_more`.
- Sticky tabs: `position: sticky; top: 0; z-index: 10; background: #fff`.
- Relative time: "5m ago", "3h ago", "2d ago" helper.
- Card summary state: `idle → loading → summary` with a "Show original" toggle.
