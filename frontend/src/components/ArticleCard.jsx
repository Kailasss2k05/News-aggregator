import { useState } from 'react'
import { timeAgo } from '../utils'

// R1: thumbnail, headline, source tag, relative timestamp. Click opens reading mode (R3).
// The Summarize button is added in Task 4.
export default function ArticleCard({ article, onOpen }) {
  const [imageFailed, setImageFailed] = useState(false)
  const showImage = article.image && !imageFailed

  return (
    <article
      className="card"
      role="button"
      tabIndex={0}
      onClick={() => onOpen(article)}
      onKeyDown={(e) => e.key === 'Enter' && onOpen(article)}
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
        {article.description && <p className="card-desc">{article.description}</p>}
      </div>
    </article>
  )
}
