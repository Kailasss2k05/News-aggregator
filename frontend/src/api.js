// All backend calls live here, so components never build URLs themselves.
// In development Vite proxies /api to the backend (see vite.config.js).
// For a deployed build, set VITE_API_URL, e.g. https://news-api.example.com/api
const BASE = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')

// fetch wrapper: turns network failures and non-2xx responses into readable errors.
async function request(path, options) {
  let res
  try {
    res = await fetch(BASE + path, options)
  } catch {
    throw new Error('Cannot reach the server. Is the backend running?')
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') message = body.detail
    } catch {
      // body wasn't JSON; keep the generic message
    }
    throw new Error(message)
  }
  return res.json()
}

// R1/R2/R4: one page of the feed -> { articles, page, has_more }
export function getArticles(category, page = 1, pageSize = 12) {
  const params = new URLSearchParams({ category, page, page_size: pageSize })
  return request(`/articles?${params}`)
}

// Keyword search across every category (and the providers' search, if keys exist).
export function searchArticles(q, page = 1, pageSize = 12) {
  const params = new URLSearchParams({ q, page, page_size: pageSize })
  return request(`/articles?${params}`)
}

// Personalised feed ranked from this user's history and bookmarks.
export function getForYou(page = 1, pageSize = 12) {
  const params = new URLSearchParams({ page, page_size: pageSize })
  return request(`/users/${getUserId()}/for-you?${params}`)
}

// "More like this" -> { articles }
export const getRelated = (article) => postJson(`/articles/${article.id}/related`, { article })

// R6: 3-bullet summary -> { bullets, engine }. The article is sent along
// in case the server no longer has it in memory (e.g. after a restart).
export const summarizeArticle = (article) =>
  postJson(`/articles/${article.id}/summarize`, { article })

// R5: anonymous user id, created once and kept in localStorage.
export function getUserId() {
  let uid = localStorage.getItem('uid')
  if (!uid) {
    uid = crypto.randomUUID()
    localStorage.setItem('uid', uid)
  }
  return uid
}

function postJson(path, body) {
  return request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

const userPath = () => `/users/${getUserId()}`

export const getBookmarks = () => request(`${userPath()}/bookmarks`)
export const addBookmark = (article) => postJson(`${userPath()}/bookmarks`, article)
export const removeBookmark = (articleId) =>
  request(`${userPath()}/bookmarks/${articleId}`, { method: 'DELETE' })

export const getHistory = () => request(`${userPath()}/history`)
export const addHistory = (article) => postJson(`${userPath()}/history`, article)
export const clearHistory = () => request(`${userPath()}/history`, { method: 'DELETE' })

// R7: question about one article -> { answer, engine }
export const askArticle = (article, question) => postJson('/chat/article', { article, question })

// R8: News Assistant -> { reply, action?: {type, value}, articles? }
export const askAssistant = (message) =>
  postJson('/chat/assistant', { user_id: getUserId(), message })

// Extra: 60-second spoken brief -> { script, engine }
export const getBrief = (category) => postJson('/chat/brief', { category })
