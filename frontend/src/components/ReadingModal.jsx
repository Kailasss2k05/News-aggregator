import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { addHistory, askArticle, getRelated } from '../api'
import { formatDate, timeAgo } from '../utils'

// R3: distraction-free reading view with Bookmark (toggle) and Add to History.
// R7: "Ask about this article" chat, answered only from the article text.
// Extra: copy/share link and "More like this" (onOpen switches to another article).
export default function ReadingModal({ article, isBookmarked, onToggleBookmark, onClose, onOpen }) {
  const [related, setRelated] = useState(null) // null = loading, [] = none
  const [copied, setCopied] = useState(false)

  // App gives the modal key={article.id}, so this runs once per article.
  useEffect(() => {
    let cancelled = false
    getRelated(article)
      .then((res) => !cancelled && setRelated(res.articles))
      .catch(() => !cancelled && setRelated([])) // optional section: hide it on error
    return () => {
      cancelled = true
    }
  }, [article])

  async function handleShare() {
    // Native share sheet on phones; clipboard elsewhere.
    if (navigator.share) {
      try {
        await navigator.share({ title: article.title, url: article.url })
        return
      } catch (e) {
        if (e.name === 'AbortError') return // user closed the share sheet
      }
    }
    try {
      await navigator.clipboard.writeText(article.url)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setError('Could not copy the link.')
    }
  }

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

  // showModal() makes the browser do the hard parts: the page behind can't be focused or
  // clicked, Esc fires onCancel, and close() gives focus back to the card that opened it.
  // (No autoFocus inside: it would move focus before the browser notes where it was.)
  // useLayoutEffect, because its cleanup runs while the <dialog> is still in the page.
  const dialogRef = useRef(null)
  useLayoutEffect(() => {
    const dialog = dialogRef.current
    dialog.showModal()
    document.body.style.overflow = 'hidden' // lock page scroll while open
    return () => {
      dialog.close()
      document.body.style.overflow = ''
    }
  }, [])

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
    <dialog
      ref={dialogRef}
      className="overlay"
      aria-labelledby="modal-title"
      onCancel={(e) => {
        e.preventDefault() // let React remove the dialog instead of the browser hiding it
        onClose()
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="modal">
        <button className="modal-close" onClick={onClose} aria-label="Close">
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
            <button className="btn" onClick={handleShare}>
              {copied ? '✓ Link copied' : '↗ Share'}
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

          {related === null && (
            <div className="related">
              <h3>More like this</h3>
              <div className="skeleton skeleton-line" />
              <div className="skeleton skeleton-line" style={{ width: '80%' }} />
            </div>
          )}
          {related?.length > 0 && (
            <section className="related">
              <h3>More like this</h3>
              <ul>
                {related.map((a) => (
                  <li key={a.id}>
                    <button onClick={() => onOpen(a)}>
                      <span className="related-title">{a.title}</span>
                      <span className="related-meta">
                        {a.source} · {timeAgo(a.published_at)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </dialog>
  )
}
