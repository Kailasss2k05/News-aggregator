import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config, db
from app.routers import articles, chat, users

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="News Aggregator API", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    sources = [name for name, key in (("newsapi", config.NEWSAPI_KEY), ("gnews", config.GNEWS_API_KEY)) if key] or ["mock"]
    mongo = db.mongo_ok()
    return {
        "status": "ok",
        "mongo": mongo,
        "storage": "mongo" if mongo else "local-file",
        "sources": sources,
        "llm": bool(config.GROQ_API_KEY),
    }


app.include_router(articles.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
