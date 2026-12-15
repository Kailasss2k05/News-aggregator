"""Article endpoints. GET /api/articles (R4). Summarize endpoint is added in Task 4."""
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models import ArticlePage
from app.services import aggregator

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
