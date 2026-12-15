import { useCallback, useEffect, useState } from 'react'
import { addBookmark, getBookmarks, removeBookmark } from './api'
import ArticleCard from './components/ArticleCard'
import BriefPlayer from './components/BriefPlayer'
import CategoryTabs from './components/CategoryTabs'
import Feed from './components/Feed'
import HistoryView from './components/HistoryView'
import NewsAssistant from './components/NewsAssistant'
import ReadingModal from './components/ReadingModal'
import './App.css'

export default function App() {
  const [view, setView] = useState('tech') // a category, 'saved' or 'history'
  const [selected, setSelected] = useState(null) // article open in reading mode

  // Bookmarks live here because the modal, the Saved view and the tab count all use them.
  const [bookmarks, setBookmarks] = useState([])
  const [bookmarksLoading, setBookmarksLoading] = useState(true)
  const [bookmarksError, setBookmarksError] = useState(null)

  function fetchBookmarks() {
    getBookmarks()
      .then(setBookmarks)
      .catch((e) => setBookmarksError(e.message))
      .finally(() => setBookmarksLoading(false))
  }

  function retryBookmarks() {
    setBookmarksLoading(true)
    setBookmarksError(null)
    fetchBookmarks()
  }

  // Load bookmarks once on startup (loading already starts as true).
  useEffect(fetchBookmarks, [])

  const isBookmarked = (id) => bookmarks.some((b) => b.id === id)

  async function toggleBookmark(article) {
    if (isBookmarked(article.id)) {
      await removeBookmark(article.id)
      setBookmarks((prev) => prev.filter((b) => b.id !== article.id))
    } else {
      await addBookmark(article)
      setBookmarks((prev) => [article, ...prev.filter((b) => b.id !== article.id)])
    }
  }

  function changeView(key) {
    setView(key)
    window.scrollTo({ top: 0 })
  }

  const closeModal = useCallback(() => setSelected(null), [])

  return (
    <div className="app">
      <header className="app-header">
        <h1>News Aggregator</h1>
        <p>Top stories from NewsAPI and GNews, in one calm feed.</p>
      </header>

      <CategoryTabs active={view} onChange={changeView} savedCount={bookmarks.length}>
        {view !== 'saved' && view !== 'history' && <BriefPlayer key={view} category={view} />}
      </CategoryTabs>

      <main className="content">
        {view === 'saved' ? (
          <SavedView
            bookmarks={bookmarks}
            loading={bookmarksLoading}
            error={bookmarksError}
            onRetry={retryBookmarks}
            onOpen={setSelected}
          />
        ) : view === 'history' ? (
          <HistoryView onOpen={setSelected} />
        ) : (
          // key={view} remounts Feed on tab change, resetting its pages (R2)
          <Feed key={view} category={view} onOpen={setSelected} />
        )}
      </main>

      <NewsAssistant onSwitchTab={changeView} onOpen={setSelected} />

      {selected && (
        <ReadingModal
          key={selected.id}
          article={selected}
          isBookmarked={isBookmarked(selected.id)}
          onToggleBookmark={toggleBookmark}
          onClose={closeModal}
        />
      )}
    </div>
  )
}

// Saved tab: the bookmarks already held in App state, shown as cards.
function SavedView({ bookmarks, loading, error, onRetry, onOpen }) {
  if (loading) {
    return (
      <div className="status">
        <span className="spinner" /> Loading bookmarks…
      </div>
    )
  }
  if (error) {
    return (
      <div className="status status-error">
        {error} <button onClick={onRetry}>Retry</button>
      </div>
    )
  }
  if (bookmarks.length === 0) {
    return <div className="status">No bookmarks yet. Open an article and press "Bookmark".</div>
  }
  return (
    <div className="grid">
      {bookmarks.map((a) => (
        <ArticleCard key={a.id} article={a} onOpen={onOpen} />
      ))}
    </div>
  )
}
