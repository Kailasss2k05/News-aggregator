"""Pydantic models shared by the routers.

`Article` is the single unified model: the frontend never sees raw NewsAPI/GNews data.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class Article(BaseModel):
    id: str                       # first 16 hex chars of sha1(url)
    title: str
    description: str = ""
    content: str = ""
    url: str
    image: Optional[str] = None
    source: str = "Unknown"
    category: str                 # tech | finance | global | sports
    published_at: str             # ISO-8601


class ArticlePage(BaseModel):
    articles: List[Article]
    page: int
    has_more: bool


class HistoryEntry(BaseModel):
    article: Article
    read_at: datetime
