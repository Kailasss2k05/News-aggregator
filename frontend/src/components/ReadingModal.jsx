import { useEffect, useState } from 'react'
import { addHistory, askArticle } from '../api'
import { formatDate, timeAgo } from '../utils'

// R3: distraction-free reading view with Bookmark (toggle) and Add to History.
// R7: "Ask about this article" chat, answered only from the article text.
export default function ReadingModal({ article, isBookmarked, onToggleBookmark, onClose }) {
  const [bookmarkBusy, setBookmarkBusy] = useState(false)
  const [historyState, setHistoryState] = useState('idle') // idle | saving | added
  const [error, setError] = useState(null)
  const [imageFailed, setImageFailed] = useState(false)

  const [qa, setQa] = useState([]) // [{ question, answer, engine, error }]
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)

  async function handleAsk(e) {
    e.preventDefault()
    const q = question.trim()
    if (!q || asking) return
    setAsking(true)
    setQuestion('')
    try {
      const res = await askArticle(article, q)
      setQa((prev) => [...prev, { question: q, answer: res.answer, engine: res.engine }])
    } catch (err) {
      setQa((prev) => [...prev, { question: q, answer: err.message, error: true }])
    } finally {
      setAsking(false)
    }
  }

  // Esc closes; lock page scroll while open.
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [onClose])

  async function handleBookmark() {
    setBookmarkBusy(true)
    setError(null)
    try {
      await onToggleBookmark(article)
    } catch (e) {
      setError(e.message)
    } finally {
      setBookmarkBusy(false)
    }
  }

  async function handleHistory() {
    setHistoryState('saving')
    setError(null)
    try {
      await addHistory(article)
      setHistoryState('added')
    } catch (e) {
      setError(e.message)
      setHistoryState('idle')
    }
  }

  // Providers often repeat the description at the start of content; don't show it twice.
  const repeatsDescription =
    article.description && article.content.startsWith(article.description.slice(0, 60))
  const showContent = article.content && !repeatsDescription

  return (
    <div className="overlay" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <button className="modal-close" onClick={onClose} aria-label="Close" autoFocus>
          ×
        </button>

        {article.image && !imageFailed && (
          <img className="modal-image" src={article.image} alt="" onError={() => setImageFailed(true)} />
        )}

        <div className="modal-body">
          <div className="card-meta">
            <span className="source-tag">{article.source}</span>
            <time dateTime={article.published_at} title={timeAgo(article.published_at)}>
              {formatDate(article.published_at)}
            </time>
          </div>

          <h2 id="modal-title" className="modal-title">{article.title}</h2>

          {article.description && <p className="modal-lead">{article.description}</p>}
          {showContent && <p className="modal-text">{article.content}</p>}

          <a className="read-full" href={article.url} target="_blank" rel="noopener noreferrer">
            Read full article on {article.source} ↗
          </a>

          <div className="modal-actions">
            <button
              className={`btn ${isBookmarked ? 'btn-active' : ''}`}
              onClick={handleBookmark}
              disabled={bookmarkBusy}
            >
              {isBookmarked ? '★ Bookmarked' : '☆ Bookmark'}
            </button>
            <button className="btn" onClick={handleHistory} disabled={historyState !== 'idle'}>
              {historyState === 'added' ? '✓ Added to History' : historyState === 'saving' ? 'Adding…' : 'Add to History'}
            </button>
          </div>

          {error && <p className="modal-error">{error}</p>}

          <section className="ask">
            <h3>Ask about this article</h3>
            {qa.map((item, i) => (
              <div key={i} className="ask-item">
                <div className="chat-msg chat-user">
                  <p>{item.question}</p>
                </div>
                <div className={`chat-msg chat-bot ${item.error ? 'chat-error' : ''}`}>
                  <p>{item.answer}</p>
                  {item.engine === 'extractive' && <small>Closest matching sentence (offline mode)</small>}
                </div>
              </div>
            ))}
            {asking && (
              <div className="chat-msg chat-bot">
                <span className="spinner spinner-small" /> Reading the article…
              </div>
            )}
            <form className="chat-input" onSubmit={handleAsk}>
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="e.g. Who is involved? What happens next?"
                maxLength={500}
              />
              <button className="btn btn-small" disabled={asking || !question.trim()}>
                Ask
              </button>
            </form>
          </section>
        </div>
      </div>
    </div>
  )
}
