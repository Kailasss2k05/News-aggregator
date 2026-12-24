import { useState } from 'react'
import { summarizeArticle } from '../api'
import { TOPICS, timeAgo } from '../utils'

const ENGINE_LABEL = {
  groq: '✨ AI summary',
  extractive: '⚡ Quick summary (offline)',
}

const CATEGORY_LABEL = Object.fromEntries(TOPICS.map((t) => [t.key, t.label]))

// R1: thumbnail, headline, source tag, relative timestamp. Click opens reading mode (R3).
// R6: "Summarize" expands the card to show 3 bullets instead of the description.
// showCategory: label the topic in mixed feeds (For You, search, Saved).
export default function ArticleCard({ article, onOpen, isBookmarked, onToggleBookmark, showCategory = false }) {
  const [bookmarkBusy, setBookmarkBusy] = useState(false)
  const [imageFailed, setImageFailed] = useState(false)
  const [summaryState, setSummaryState] = useState('idle') // idle | loading | ready | error
  const [summary, setSummary] = useState(null) // { bullets, engine }
  const [showSummary, setShowSummary] = useState(false)
  const [error, setError] = useState(null)

  const showImage = article.image && !imageFailed

  async function handleSummarize(e) {
    e.stopPropagation() // don't also open the reading modal
    if (summary) {
      setShowSummary((v) => !v) // already fetched: just toggle
      return
    }
    setSummaryState('loading')
    setError(null)
    try {
      setSummary(await summarizeArticle(article))
      setShowSummary(true)
      setSummaryState('ready')
    } catch (err) {
      setError(err.message)
      setSummaryState('error')
    }
  }

  async function handleBookmark(e) {
    e.stopPropagation()
    setBookmarkBusy(true)
    try {
      await onToggleBookmark(article)
    } catch (err) {
      setError(err.message)
    } finally {
      setBookmarkBusy(false)
    }
  }

  const saved = isBookmarked?.(article.id)

  const buttonLabel =
    summaryState === 'loading' ? 'Summarizing…' : !summary ? 'Summarize' : showSummary ? 'Show original' : 'Show summary'

  return (
    // The whole card is clickable with a mouse; keyboard and screen-reader users
    // get a real <button> on the headline (no buttons nested inside a "button").
    <article className={`card ${showSummary ? 'card-expanded' : ''}`} onClick={() => onOpen(article)}>
      {showImage ? (
        <img
          className="card-thumb"
          src={article.image}
          alt=""
          loading="lazy"
          onError={() => setImageFailed(true)}
        />
      ) : (
        <div className="card-thumb card-thumb-empty">{article.source.charAt(0)}</div>
      )}
      <div className="card-body">
        <div className="card-meta">
          <span className="source-tag">{article.source}</span>
          {showCategory && CATEGORY_LABEL[article.category] && (
            <span className="category-tag">{CATEGORY_LABEL[article.category]}</span>
          )}
          <time dateTime={article.published_at}>{timeAgo(article.published_at)}</time>
        </div>
        <h2 className="card-title">
          <button
            className="card-title-btn"
            onClick={(e) => {
              e.stopPropagation()
              onOpen(article)
            }}
          >
            {article.title}
          </button>
        </h2>

        {showSummary ? (
          <div className="summary">
            <span className="summary-label">{ENGINE_LABEL[summary.engine] || 'Summary'}</span>
            <ul>
              {summary.bullets.map((b, i) => (
                <li key={i}>{b}</li>
              ))}
            </ul>
          </div>
        ) : (
          article.description && <p className="card-desc">{article.description}</p>
        )}

        <div className="card-footer">
          <button className="btn btn-small" onClick={handleSummarize} disabled={summaryState === 'loading'}>
            {summaryState === 'loading' && <span className="spinner spinner-small" />}
            {buttonLabel}
          </button>
          {onToggleBookmark && (
            <button
              className={`icon-btn ${saved ? 'icon-btn-active' : ''}`}
              onClick={handleBookmark}
              disabled={bookmarkBusy}
              aria-pressed={saved}
              aria-label={saved ? 'Remove bookmark' : 'Bookmark'}
              title={saved ? 'Remove bookmark' : 'Bookmark'}
            >
              {saved ? '★' : '☆'}
            </button>
          )}
          {error && <span className="card-error">{error}</span>}
        </div>
      </div>
    </article>
  )
}
