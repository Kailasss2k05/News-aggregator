import { useCallback, useEffect, useRef, useState } from 'react'
import ArticleCard from './ArticleCard'

// R1: infinite scroll feed. `fetchPage(page)` returns { articles, page, has_more },
// so the same component shows a category, search results or the For You feed.
// App renders <Feed key=...>, so switching tabs remounts this component and all
// state below starts fresh (that's the "reset and reload" in R2).
export default function Feed({ fetchPage, cardProps, emptyMessage = 'No articles here right now.', header }) {
  const [articles, setArticles] = useState([])
  const [page, setPage] = useState(0) // last page loaded
  const [hasMore, setHasMore] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const sentinelRef = useRef(null) // invisible div after the last card
  const loadingRef = useRef(false) // sync guard so two triggers can't fetch the same page

  // Keep the latest fetchPage in a ref so a new function identity from the
  // parent doesn't rebuild the observer on every render.
  const fetchRef = useRef(fetchPage)
  useEffect(() => {
    fetchRef.current = fetchPage
  }, [fetchPage])

  const loadMore = useCallback(async () => {
    if (loadingRef.current || !hasMore) return
    loadingRef.current = true
    setLoading(true)
    setError(null)
    try {
      const data = await fetchRef.current(page + 1)
      // Skip any article we already show, so cards never repeat.
      setArticles((prev) => {
        const seen = new Set(prev.map((a) => a.id))
        return [...prev, ...data.articles.filter((a) => !seen.has(a.id))]
      })
      setPage(data.page)
      setHasMore(data.has_more)
    } catch (e) {
      setError(e.message)
    } finally {
      loadingRef.current = false
      setLoading(false)
    }
  }, [page, hasMore])

  // When the sentinel comes within 300px of the viewport, load the next page.
  // The observer is rebuilt after each load, so if the screen still isn't full
  // it fires again straight away and keeps filling.
  useEffect(() => {
    const el = sentinelRef.current
    if (!el || error) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting) loadMore()
      },
      { rootMargin: '300px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [loadMore, error])

  const firstLoad = loading && articles.length === 0

  return (
    <section>
      {header}
      <div className="grid" aria-busy={loading}>
        {articles.map((a) => (
          <ArticleCard key={a.id} article={a} {...cardProps} />
        ))}
        {firstLoad && Array.from({ length: 6 }, (_, i) => <SkeletonCard key={`sk${i}`} />)}
      </div>

      <div ref={sentinelRef} />

      {loading && !firstLoad && (
        <div className="status">
          <span className="spinner" /> Loading articles…
        </div>
      )}
      {error && (
        <div className="status status-error">
          {error} <button onClick={loadMore}>Retry</button>
        </div>
      )}
      {!loading && !error && !hasMore && articles.length === 0 && <div className="status">{emptyMessage}</div>}
      {!loading && !error && !hasMore && articles.length > 0 && (
        <div className="status">You're all caught up ✓</div>
      )}
    </section>
  )
}

// Grey placeholder shaped like a card, shown while the first page loads.
function SkeletonCard() {
  return (
    <div className="card card-skeleton" aria-hidden="true">
      <div className="card-thumb skeleton" />
      <div className="card-body">
        <div className="skeleton skeleton-line" style={{ width: '40%' }} />
        <div className="skeleton skeleton-line skeleton-title" />
        <div className="skeleton skeleton-line skeleton-title" style={{ width: '70%' }} />
        <div className="skeleton skeleton-line" />
        <div className="skeleton skeleton-line" style={{ width: '85%' }} />
      </div>
    </div>
  )
}
