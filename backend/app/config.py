import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BACKEND_DIR = Path(__file__).resolve().parent.parent

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
MONGODB_DB = os.getenv("MONGODB_DB", "news_aggregator")
NEWSAPI_KEY = os.getenv("NEWSAPI_KEY", "")
GNEWS_API_KEY = os.getenv("GNEWS_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL") or "qwen/qwen3.8-27b"

# Comma-separated list, e.g. "http://localhost:5173,https://news.example.com"
FRONTEND_ORIGINS = [
    o.strip()
    for o in (os.getenv("FRONTEND_ORIGIN") or "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]

# Where bookmarks, history and summaries are kept. Decided once, at startup:
#   auto  = MongoDB if it answers at startup, otherwise the local file
#   mongo = always MongoDB (use this in production: an outage gives errors, never an empty list)
#   file  = always the local file
STORAGE = (os.getenv("STORAGE") or "auto").strip().lower()
if STORAGE not in ("auto", "mongo", "file"):
    raise ValueError("STORAGE must be auto, mongo or file")

# The local file used when MongoDB isn't.
LOCAL_STORE_FILE = os.getenv("LOCAL_STORE_FILE") or str(BACKEND_DIR / "local_store.json")

# Set SIMULATE_LATENCY=0 to skip the 0.8 s "AI request" delay of the offline summariser.
SIMULATE_LATENCY = os.getenv("SIMULATE_LATENCY", "1") != "0"
