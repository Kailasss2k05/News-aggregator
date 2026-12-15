import { useCallback, useEffect, useRef, useState } from 'react'
import { getArticles } from '../api'
import ArticleCard from './ArticleCard'

// R1: infinite scroll feed for one category.
// App renders <Feed key={category}>, so switching tabs remounts this component
// and all state below starts fresh (that's the "reset and reload" in R2).
export default function Feed({ category, onOpen }) {
  const [articles, setArticles] = useState([])
  const [page, setPage] = useState(0) // last page loaded
  const [hasMore, setHasMore] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const sentinelRef = useRef(null) // invisible div after the last card
  const loadingRef = useRef(false) // sync guard so two triggers can't fetch the same page

  const loadMore = useCallback(async () => {
    if (loadingRef.current || !hasMore) return
    loadingRef.current = true
    setLoading(true)
    setError(null)
    try {
      const data = await getArticles(category, page + 1)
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
  }, [category, page, hasMore])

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

  return (
    <section>
      <div className="grid">
        {articles.map((a) => (
          <ArticleCard key={a.id} article={a} onOpen={onOpen} />
        ))}
      </div>

      <div ref={sentinelRef} />

      {loading && (
        <div className="status">
          <span className="spinner" /> Loading articles…
        </div>
      )}
      {error && (
        <div className="status status-error">
          {error} <button onClick={loadMore}>Retry</button>
        </div>
      )}
      {!loading && !error && !hasMore && articles.length === 0 && (
        <div className="status">No articles in this category right now.</div>
      )}
      {!loading && !error && !hasMore && articles.length > 0 && (
        <div className="status">You're all caught up ✓</div>
      )}
    </section>
  )
}
