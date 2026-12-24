import { useCallback, useEffect, useRef, useState } from 'react'
import { addBookmark, getArticles, getBookmarks, getForYou, removeBookmark, searchArticles } from './api'
import ArticleCard from './components/ArticleCard'
import BriefPlayer from './components/BriefPlayer'
import CategoryTabs from './components/CategoryTabs'
import Feed from './components/Feed'
import HistoryView from './components/HistoryView'
import NewsAssistant from './components/NewsAssistant'
import ReadingModal from './components/ReadingModal'
import { useHashView, useTheme } from './hooks'
import { TOPICS } from './utils'
import './App.css'

const CATEGORY_KEYS = TOPICS.map((t) => t.key)
const VIEWS = [...CATEGORY_KEYS, 'foryou', 'saved', 'history', 'search']

export default function App() {
  // The current view lives in the URL hash (#/sports, #/search?q=ai) so the
  // back button and shared links work.
  const [view, navigate] = useHashView(VIEWS)
  const [selected, setSelected] = useState(null) // article open in reading mode
  const [theme, toggleTheme] = useTheme()

  // Bookmarks live here because the modal, the cards, the Saved view and the tab count all use them.
  const [bookmarks, setBookmarks] = useState([])
  const [bookmarksLoading, setBookmarksLoading] = useState(true)
  const [bookmarksError, setBookmarksError] = useState(null)
  const touchedRef = useRef(new Set()) // ids starred or unstarred since the page opened

  function fetchBookmarks() {
    getBookmarks()
      // If the user clicked a star while this request was running, their click is newer than this list.
      // Their starred articles are already in `prev`, so add only the ones they haven't touched.
      .then((saved) =>
        setBookmarks((prev) => {
          const clicked = prev.filter((b) => touchedRef.current.has(b.id))
          return [...clicked, ...saved.filter((b) => !touchedRef.current.has(b.id))]
        }),
      )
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

  const bookmarkIds = new Set(bookmarks.map((b) => b.id))
  const isBookmarked = (id) => bookmarkIds.has(id)

  const withArticle = (article) => (prev) => [article, ...prev.filter((b) => b.id !== article.id)]
  const withoutArticle = (article) => (prev) => prev.filter((b) => b.id !== article.id)

  // Optimistic: update the UI first, then undo it if the server says no. The undo touches
  // only this article, because others may have been starred while the request was running.
  async function toggleBookmark(article) {
    const removing = isBookmarked(article.id)
    touchedRef.current.add(article.id)
    const apply = removing ? withoutArticle(article) : withArticle(article)
    const undo = removing ? withArticle(article) : withoutArticle(article)
    setBookmarks(apply)
    try {
      if (removing) await removeBookmark(article.id)
      else await addBookmark(article)
    } catch (e) {
      setBookmarks(undo)
      throw e // the caller shows the error message
    }
  }

  function changeView(name, q = '') {
    navigate({ name, q })
    window.scrollTo({ top: 0 })
  }

  const search = (q) => changeView('search', q.trim())
  const closeModal = useCallback(() => setSelected(null), [])

  // Going to another view (Back button, search, assistant) closes the open article.
  useEffect(() => {
    window.addEventListener('hashchange', closeModal)
    return () => window.removeEventListener('hashchange', closeModal)
  }, [closeModal])

  const cardProps = { onOpen: setSelected, isBookmarked, onToggleBookmark: toggleBookmark }
  const isCategory = CATEGORY_KEYS.includes(view.name)

  let main
  if (view.name === 'saved') {
    main = (
      <SavedView
        bookmarks={bookmarks}
        loading={bookmarksLoading}
        error={bookmarksError}
        onRetry={retryBookmarks}
        cardProps={cardProps}
      />
    )
  } else if (view.name === 'history') {
    main = <HistoryView onOpen={setSelected} />
  } else if (view.name === 'search') {
    main = (
      <Feed
        key={`search:${view.q}`}
        fetchPage={(page) => searchArticles(view.q, page)}
        cardProps={{ ...cardProps, showCategory: true }}
        emptyMessage={`No articles match "${view.q}". Try another keyword.`}
        header={<h2 className="view-header">Results for “{view.q}”</h2>}
      />
    )
  } else if (view.name === 'foryou') {
    main = (
      <Feed
        key="foryou"
        fetchPage={(page) => getForYou(page)}
        cardProps={{ ...cardProps, showCategory: true }}
        header={
          <p className="view-header view-hint">
            Picked from what you read and save. Open a few articles and add them to History to tune it.
          </p>
        }
      />
    )
  } else {
    // key={view.name} remounts Feed on tab change, resetting its pages (R2)
    main = (
      <Feed
        key={view.name}
        fetchPage={(page) => getArticles(view.name, page)}
        cardProps={cardProps}
        emptyMessage="No articles in this category right now."
      />
    )
  }

  return (
    <div className="app">
      <header className="app-header">
        <div className="brand">
          <h1>News Aggregator</h1>
          <p>Top stories from NewsAPI and GNews, in one calm feed.</p>
        </div>
        <div className="header-tools">
          <SearchBox key={view.q} initial={view.q} onSearch={search} />
          <button
            className="icon-btn theme-toggle"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
            title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
          >
            {theme === 'dark' ? '☀' : '☾'}
          </button>
        </div>
      </header>

      <CategoryTabs active={view.name} onChange={changeView} savedCount={bookmarks.length}>
        {isCategory && <BriefPlayer key={view.name} category={view.name} />}
      </CategoryTabs>

      <main className="content">{main}</main>

      <BackToTop />
      <NewsAssistant onSwitchTab={changeView} onOpen={setSelected} onSearch={search} />

      {selected && (
        <ReadingModal
          key={selected.id}
          article={selected}
          isBookmarked={isBookmarked(selected.id)}
          onToggleBookmark={toggleBookmark}
          onClose={closeModal}
          onOpen={setSelected}
        />
      )}
    </div>
  )
}

// Header search. Press "/" anywhere to jump into it, Esc to leave.
function SearchBox({ initial, onSearch }) {
  const [value, setValue] = useState(initial)
  const inputRef = useRef(null)

  useEffect(() => {
    function onKey(e) {
      const typing = ['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)
      const modalOpen = document.querySelector('dialog[open]')
      if (e.key === '/' && !typing && !modalOpen && !e.metaKey && !e.ctrlKey) {
        e.preventDefault()
        inputRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  return (
    <form
      className="search"
      role="search"
      onSubmit={(e) => {
        e.preventDefault()
        if (value.trim()) onSearch(value)
      }}
    >
      <input
        ref={inputRef}
        type="search"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => e.key === 'Escape' && e.currentTarget.blur()}
        placeholder="Search news…  ( / )"
        aria-label="Search news"
        maxLength={100}
      />
    </form>
  )
}

// Floating "back to top" button once the user has scrolled a long way.
function BackToTop() {
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const onScroll = () => setVisible(window.scrollY > 1200)
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  if (!visible) return null
  return (
    <button className="back-to-top" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })} aria-label="Back to top">
      ↑
    </button>
  )
}

// Saved tab: the bookmarks already held in App state, shown as cards.
function SavedView({ bookmarks, loading, error, onRetry, cardProps }) {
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
    return <div className="status">No bookmarks yet. Press ☆ on a card or "Bookmark" in an article.</div>
  }
  return (
    <div className="grid">
      {bookmarks.map((a) => (
        <ArticleCard key={a.id} article={a} {...cardProps} showCategory />
      ))}
    </div>
  )
}
