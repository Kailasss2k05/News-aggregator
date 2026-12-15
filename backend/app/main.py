import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config, db
from app.routers import articles

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="News Aggregator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[config.FRONTEND_ORIGIN, "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    sources = [name for name, key in (("newsapi", config.NEWSAPI_KEY), ("gnews", config.GNEWS_API_KEY)) if key] or ["mock"]
    return {"status": "ok", "mongo": db.mongo_ok(), "sources": sources, "llm": bool(config.GROQ_API_KEY)}


app.include_router(articles.router, prefix="/api")
# TODO (Task 3, 5): users and chat routers
# from app.routers import users, chat
# app.include_router(users.router, prefix="/api")
# app.include_router(chat.router, prefix="/api")
