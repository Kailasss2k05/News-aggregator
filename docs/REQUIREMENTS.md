# Requirements — News Aggregator

**Mission:** a personalised news aggregation platform that consolidates content from multiple news APIs into a clean, distraction-free reading feed with smart bookmarking.

## Mandatory (from the Quantiphi problem statement)
| ID | Requirement | Acceptance criteria |
|---|---|---|
| R1 | Infinite scroll feed | Cards show thumbnail, headline, source tag and relative timestamp. More articles load automatically when the user nears the bottom. No duplicate cards. Loading indicator; stops with "You're all caught up" when `has_more` is false. |
| R2 | Category tabs | Sticky horizontal bar (stays visible while scrolling) with **Tech, Finance, Global, Sports** (plus Saved and History views). Switching a tab resets and reloads the feed for that topic. |
| R3 | Reading mode | Clicking a card opens a modal with image, title, source, date, body (description + content) and a "Read full article" link. Buttons: **Bookmark** (toggle) and **Add to History**. Esc / overlay click closes it. |
| R4 | Content aggregation pipeline | Backend fetches from NewsAPI and/or GNews, normalises both schemas into one `Article` model, de-duplicates by URL, sorts newest first, caches in Mongo, paginates. Falls back to mock data if no keys or API errors. |
| R5 | History / bookmark persistence | MongoDB stores per-user JSON documents with bookmarks and reading history. Data survives page reloads and server restarts. User identified by an anonymous UUID kept in localStorage. |
| R6 | Summarization engine ("Vibe Check") | "Summarize" button on each card. Backend makes an AI request (Groq LLM; simulated extractive fallback if unavailable) and returns **exactly 3 bullet points**. The card expands to show the summary instead of the full content, with a toggle back. Spinner while waiting. Summaries cached in Mongo. |

## Extra features (chatbot capabilities)
| ID | Feature | Acceptance criteria |
|---|---|---|
| R7 | Ask-this-article chat | Inside reading mode, the user asks questions about the article. Answer is grounded only in the article text (Groq with the article as context; fallback returns the most relevant sentence or "The article doesn't mention that"). |
| R8 | News Assistant chatbot | Floating chat button. Understands natural-language commands: "show me sports news" (switch tab), "find news about &lt;topic&gt;" (keyword search), "summarize my bookmarks" (digest of saved articles), "what did I read today?" (today's history). Unknown input → help message listing commands. |

## Non-functional
- Works with zero API keys (mock data + extractive summary) so the demo never breaks.
- No secrets in the repository; `.env.example` documents variables.
- Clean, readable UI; responsive card grid.
- README explains setup, architecture, requirement status and how AI was used.

## Out of scope
Login/auth, deployment, Docker, Redis, TypeScript, tests beyond quick manual checks.
