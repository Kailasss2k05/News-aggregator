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
3. If nothing came back → the last real headlines (memory, then expired Mongo cache), else `mock_articles.json` filtered by category.
4. Paginate the pool: `items = pool[(page-1)*page_size : page*page_size]`, `has_more = page*page_size < len(pool)`.
5. Keep a dict `id → article` (or store pool in Mongo) so summarize/chat can look up an article by id.

## MongoDB collections
```js
users:          { _id: "<user_id>", bookmarks: [Article], history: [{ article: Article, read_at: ISODate }] }
articles_cache: { _id: "<category>", articles: [Article], fetched_at: ISODate }
summaries:      { _id: "<article_id>", bullets: [str, str, str], engine: "groq", created_at: ISODate }
```
- Bookmark add: one `$set` with an aggregation pipeline (MongoDB 4.2+): new list = [article] + every bookmark with another id. A single update is atomic, so a failure can't lose the old copy. Remove: `$pull: {bookmarks: {id: article_id}}`.
- History add: `$push` with `$slice: -50` (keep the last 50), filtered on "this article was not added in the last minute". Filter and push are one atomic update, so a double click can't save twice.

## API contract
| Method | Path | Body / query | Response |
|---|---|---|---|
| GET | `/api/health` | – | `{status, mongo: bool, storage, sources: [..], llm: bool}` |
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

`storage` in `/api/health` is `"mongo"` or `"local-file"`. User endpoints answer 503 if the store fails. User ids must match `^[A-Za-z0-9_-]{1,64}$`.

## v1.1: storage, resilience and personalisation
- **`app/db.py`** answers two questions. `enabled()`: do we use Mongo at all? Decided once at startup (`STORAGE=auto|mongo|file`). `call(operation)`: every Mongo operation goes through it. If no server is found (`ServerSelectionTimeoutError`, a 2 s wait), the circuit breaker opens: calls fail at once, and every 30 s a single call probes. Other errors don't open it, so one user's failed write can't affect others.
- **`app/store.py`** reads/writes users and summaries, in Mongo or in a JSON file (`LOCAL_STORE_FILE`, atomic write under a lock, single process only). It never switches while running: a failure is `StoreError` → 503. Every record is checked when the file is read. If any is bad, the original is copied to `*.corrupt-<time>` and the app continues with the good records.
- **Aggregator threads:** `_pool_executor` builds categories, `_http_executor` calls providers. They must stay separate, because a task that waits for another task in its own pool can deadlock. A lock per category and per search query means identical requests share one provider call.
- **Provider failures:** a fetch returns `None` when it failed and `[]` when there was nothing. Failures are cached for 2 min, results for 15 min (search: 10 min). GNews calls are spaced 1.1 s apart (the free plan allows 1 per second), so a cold start of all four categories takes about 4 s with a GNews key.
- **Search:** our articles must contain every word; results from NewsAPI `/v2/everything` and GNews `/api/v4/search` are always kept, ranked below visible matches, with a keyword-based category guess.
- **`services/recommender.py`:** keywords = title (without " - Publisher") + description, minus stopwords and stock news phrases; IDF-weighted over the current pool. For You score = keyword match scaled to 0..1 + share of reading in that category (0..1); seen articles are excluded. Related = IDF-weighted overlap normalised by both lengths, with at least 1 shared keyword in the same category or 2 across categories, one per title.
- **Reading modal:** a native `<dialog>` opened with `showModal()`, so the browser handles focus, Esc and blocking the page behind it.

## Summarization flow (R6)
1. Return cached summary from `summaries` if present.
2. Text = title + description + content.
3. If `GROQ_API_KEY`: Groq chat completion, `response_format={"type": "json_object"}`, system prompt: *"Summarise the news article in exactly 3 short bullet points. Use only facts in the text. Return JSON {\"bullets\": [..3 strings..]}."*, temperature 0.2, timeout 15 s. Validate exactly 3 non-empty strings.
4. On missing key / error / bad output → `time.sleep(0.8)` in a worker thread (simulated latency) + extractive summary (top 3 sentences by word-frequency score, original order; pad from description if fewer).
5. Save LLM summaries to `summaries` (extractive ones are instant to recompute), return `{bullets, engine}`.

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
