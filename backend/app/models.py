"""Pydantic models shared by the routers.

`Article` is the single unified model: the frontend never sees raw NewsAPI/GNews data.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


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


class SummarizeRequest(BaseModel):
    article: Optional[Article] = None  # sent by the frontend in case the server has no copy


class RelatedReply(BaseModel):
    articles: List[Article]


class Summary(BaseModel):
    bullets: List[str]   # always exactly 3
    engine: str          # "groq" | "extractive"


# ---------- chat (R7, R8) ----------

class ArticleQuestion(BaseModel):
    article: Article
    question: str = Field(..., min_length=1, max_length=500)


class ArticleAnswer(BaseModel):
    answer: str
    engine: str          # "groq" | "extractive"


class AssistantRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=500)


class AssistantAction(BaseModel):
    type: str            # "switch_tab" | "search"
    value: str


class BriefRequest(BaseModel):
    category: str = "tech"


class BriefReply(BaseModel):
    script: str
    engine: str          # "groq" | "extractive"


class AssistantReply(BaseModel):
    reply: str
    action: Optional[AssistantAction] = None
    articles: Optional[List[Article]] = None
