"""Chatbot endpoints: Ask-this-article (R7) and the News Assistant (R8).

Plain `def` endpoints: FastAPI runs them in a worker thread, so blocking
Groq/Mongo calls don't freeze the server.
"""
from fastapi import APIRouter

from app.models import ArticleAnswer, ArticleQuestion, AssistantReply, AssistantRequest
from app.services import assistant

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/article", response_model=ArticleAnswer)
def ask_article(body: ArticleQuestion):
    return assistant.answer_question(body.article.model_dump(), body.question.strip())


@router.post("/assistant", response_model=AssistantReply)
def news_assistant(body: AssistantRequest):
    return assistant.handle_message(body.user_id, body.message)


@router.post("/brief")
def news_brief(body: dict):
    """Extra: 60-second spoken brief for a category -> {script, engine}."""
    category = str(body.get("category", "tech")).lower()
    if category not in assistant.TAB_LABEL:
        category = "tech"
    return assistant.make_brief(category)
