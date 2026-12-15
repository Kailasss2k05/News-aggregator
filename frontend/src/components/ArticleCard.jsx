import { useState } from 'react'
import { summarizeArticle } from '../api'
import { timeAgo } from '../utils'

const ENGINE_LABEL = {
  groq: '✨ AI summary',
  extractive: '⚡ Quick summary (offline)',
}

// R1: thumbnail, headline, source tag, relative timestamp. Click opens reading mode (R3).
// R6: "Summarize" expands the card to show 3 bullets instead of the description.
export default function ArticleCard({ article, onOpen }) {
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

  const buttonLabel =
    summaryState === 'loading' ? 'Summarizing…' : !summary ? 'Summarize' : showSummary ? 'Show original' : 'Show summary'

  return (
    <article
      className={`card ${showSummary ? 'card-expanded' : ''}`}
      role="button"
      tabIndex={0}
      onClick={() => onOpen(article)}
      // Only react to Enter on the card itself, not on the button inside it.
      onKeyDown={(e) => e.key === 'Enter' && e.target === e.currentTarget && onOpen(article)}
    >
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
          <time dateTime={article.published_at}>{timeAgo(article.published_at)}</time>
        </div>
        <h2 className="card-title">{article.title}</h2>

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
          {error && <span className="card-error">{error}</span>}
        </div>
      </div>
    </article>
  )
}
