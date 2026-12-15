import { useState } from 'react'

// "5m ago", "3h ago", "2d ago"
function timeAgo(iso) {
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return ''
  const minutes = Math.max(0, Math.floor((Date.now() - then) / 60000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

// R1: thumbnail, headline, source tag, relative timestamp.
// onOpen (reading modal) is wired in Task 3, the Summarize button in Task 4.
export default function ArticleCard({ article, onOpen }) {
  const [imageFailed, setImageFailed] = useState(false)
  const showImage = article.image && !imageFailed

  return (
    <article className="card" onClick={() => onOpen?.(article)}>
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
        {article.description && <p className="card-desc">{article.description}</p>}
      </div>
    </article>
  )
}
