import { useEffect, useState } from 'react'
import { addHistory } from '../api'
import { formatDate, timeAgo } from '../utils'

// R3: distraction-free reading view with Bookmark (toggle) and Add to History.
// Ask-this-article chat (R7) is added in Task 5.
export default function ReadingModal({ article, isBookmarked, onToggleBookmark, onClose }) {
  const [bookmarkBusy, setBookmarkBusy] = useState(false)
  const [historyState, setHistoryState] = useState('idle') // idle | saving | added
  const [error, setError] = useState(null)
  const [imageFailed, setImageFailed] = useState(false)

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
        </div>
      </div>
    </div>
  )
}
