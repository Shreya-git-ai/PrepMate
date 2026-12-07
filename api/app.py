"""
PrepMate FastAPI backend.

Connects:
PDF ingestion -> topic tagging -> ChromaDB
Question -> RAG answer
Topic -> Quiz generation
Quiz result -> Mastery tracking
"""

import os
import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI  # type: ignore[reportMissingImports]
from fastapi.middleware.cors import CORSMiddleware  # type: ignore[reportMissingImports]

from api.exceptions import register_exception_handlers
from api.routers import auth, ingestion, qna, quiz, mastery, topics, revision

@asynccontextmanager
async def lifespan(_app):
    logging.getLogger(__name__).info("Groq API key status: %s", get_groq_status())
    yield


app = FastAPI(
    title="PrepMate API",
    description="Authenticated study assistant API for PDF ingestion, scoped retrieval, quizzes, revision, and mastery. Use the bearer token from /auth/login for protected routes.",
    version="1.0.0",
    lifespan=lifespan,
)

_GROQ_STATUS_TTL_SECONDS = 60
_groq_status_lock = threading.Lock()
_groq_status_checked_at = 0.0
_groq_status_value = "missing"


def get_groq_status() -> str:
    """Validate the configured key with a short authenticated models request."""
    global _groq_status_checked_at, _groq_status_value
    now = time.monotonic()
    if now - _groq_status_checked_at < _GROQ_STATUS_TTL_SECONDS:
        return _groq_status_value
    with _groq_status_lock:
        now = time.monotonic()
        if now - _groq_status_checked_at < _GROQ_STATUS_TTL_SECONDS:
            return _groq_status_value
        key = os.getenv("GROQ_API_KEY", "").strip()
        if not key or key.lower() in {"dummy", "your_groq_api_key_here"}:
            _groq_status_value = "missing"
        else:
            try:
                from groq import Groq

                Groq(api_key=key, timeout=3.0, max_retries=0).models.list()
                _groq_status_value = "configured"
            except Exception as exc:
                _groq_status_value = "invalid"
                # Do not include provider body text, which may contain request data.
                logging.getLogger(__name__).warning(
                    "Groq health check failed (%s)", type(exc).__name__
                )
        _groq_status_checked_at = time.monotonic()
        return _groq_status_value

# Frontend (Vite dev server) se requests allow karne ke liye.
# Production mein FRONTEND_URL .env se aayega (Vercel/Netlify URL).
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        FRONTEND_URL,
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://localhost:8081",
        "http://127.0.0.1:8081",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(auth.router)
app.include_router(ingestion.router)
app.include_router(qna.router)
app.include_router(quiz.router)
app.include_router(mastery.router)
app.include_router(topics.router)
app.include_router(revision.router)


@app.get("/")
def home():
    return {"message": "Prepmate API"}


@app.get("/health")
def health():
    return {"status": "ok", "groq": get_groq_status()}
