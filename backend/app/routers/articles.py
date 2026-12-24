"""Article endpoints: the feed (R4) and the Summarization Engine (R6)."""
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models import ArticlePage, RelatedReply, SummarizeRequest, Summary
from app.services import aggregator, recommender, summarizer

router = APIRouter(tags=["articles"])


@router.get("/articles", response_model=ArticlePage)
def list_articles(
    category: str = "tech",
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=50),
    q: Optional[str] = None,
):
    """Paginated feed for one category. If `q` is given, search all categories instead."""
    category = category.lower()
    if category not in aggregator.CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown category '{category}'. Use one of: {', '.join(aggregator.CATEGORIES)}",
        )
    q = q.strip() if q else None
    return aggregator.get_articles(category, page, page_size, q)


def find_article(article_id: str, body: Optional[SummarizeRequest]) -> dict:
    """The server's copy of an article if it has one, otherwise the copy sent
    in the body (e.g. after a server restart, or an old bookmark)."""
    article = aggregator.ARTICLE_INDEX.get(article_id)
    if article is None and body and body.article and body.article.id == article_id:
        article = body.article.model_dump()
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found. Reload the feed and try again.")
    return article


@router.post("/articles/{article_id}/summarize", response_model=Summary)
def summarize_article(article_id: str, body: Optional[SummarizeRequest] = None):
    """3-bullet summary.

    A plain `def` (not async) so FastAPI runs it in a worker thread and the
    blocking Groq call / simulated delay don't freeze other requests.
    """
    return summarizer.summarize(find_article(article_id, body))


@router.post("/articles/{article_id}/related", response_model=RelatedReply)
def related_articles(article_id: str, body: Optional[SummarizeRequest] = None, limit: int = Query(4, ge=1, le=12)):
    """"More like this": articles sharing the most keywords with this one."""
    return {"articles": recommender.related(find_article(article_id, body), limit)}
