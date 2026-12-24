import { useEffect, useState } from 'react'
import { clearHistory, getHistory } from '../api'
import { timeAgo } from '../utils'

// R5: reading history, newest first. Fetched fresh each time the tab is opened.
export default function HistoryView({ onOpen }) {
  const [entries, setEntries] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  function fetchHistory() {
    getHistory()
      .then(setEntries)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }

  function retry() {
    setLoading(true)
    setError(null)
    fetchHistory()
  }

  // Fetch on mount (loading already starts as true).
  useEffect(fetchHistory, [])

  const [clearing, setClearing] = useState(false)

  async function handleClear() {
    if (!window.confirm('Clear your whole reading history? This cannot be undone.')) return
    setClearing(true)
    try {
      await clearHistory()
      setEntries([])
    } catch (e) {
      setError(e.message)
    } finally {
      setClearing(false)
    }
  }

  if (loading) {
    return (
      <div className="status">
        <span className="spinner" /> Loading history…
      </div>
    )
  }
  if (error) {
    return (
      <div className="status status-error">
        {error} <button onClick={retry}>Retry</button>
      </div>
    )
  }
  if (entries.length === 0) {
    return <div className="status">No reading history yet. Open an article and press "Add to History".</div>
  }

  return (
    <>
    <div className="view-header history-header">
      <span>
        {entries.length} {entries.length === 1 ? 'article' : 'articles'} read
      </span>
      <button className="btn btn-small" onClick={handleClear} disabled={clearing}>
        {clearing ? 'Clearing…' : 'Clear history'}
      </button>
    </div>
    <ul className="history-list">
      {entries.map(({ article, read_at }) => (
        <li key={`${article.id}-${read_at}`}>
          <button className="history-item" onClick={() => onOpen(article)}>
            <span className="history-title">{article.title}</span>
            <span className="history-meta">
              {article.source} · read {timeAgo(read_at)}
            </span>
          </button>
        </li>
      ))}
    </ul>
    </>
  )
}
