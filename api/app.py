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
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import HTTPException
from sqlalchemy import inspect, text

from fastapi import FastAPI  # type: ignore[reportMissingImports]
from fastapi.middleware.cors import CORSMiddleware  # type: ignore[reportMissingImports]

from api.exceptions import register_exception_handlers
from api.routers import auth, ingestion, qna, quiz, mastery, topics, revision

logging.basicConfig(level=logging.INFO)

@asynccontextmanager
async def lifespan(_app):
    if os.getenv("ENV", "development").lower() == "production":
        from api.deployment_config import validate_production_environment
        try:
            validate_production_environment()
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
    if os.getenv("ENV", "development").lower() == "production":
        threading.Thread(target=_warm_embeddings, daemon=True, name="embedding-warmup").start()
        from RAG.config import check_configured_models
        threading.Thread(target=check_configured_models, daemon=True, name="groq-model-check").start()
    logging.getLogger(__name__).info("Groq API key status: %s", get_groq_status())
    yield


app = FastAPI(
    title="PrepMate API",
    description="Authenticated study assistant API for PDF ingestion, scoped retrieval, quizzes, revision, and mastery. Use the bearer token from /auth/login for protected routes.",
    version="1.0.0",
    lifespan=lifespan,
)


def _warm_embeddings():
    try:
        from embeddings import embed_query
        embed_query("warmup")
    except Exception:
        logging.getLogger(__name__).exception("Embedding warmup failed")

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

def _cors_origins(environment, configured, frontend_url=None):
    is_production = environment.lower() == "production"
    value = (configured or "").strip()
    if is_production and not value:
        raise RuntimeError("CORS_ORIGINS must name the deployed frontend in production")
    if not value:
        value = frontend_url or "http://localhost:5173"
    origins = [origin.strip() for origin in value.split(",") if origin.strip()]
    if not is_production:
        origins.extend([
            "http://localhost:5173", "http://127.0.0.1:5173",
            "http://localhost:8080", "http://127.0.0.1:8080",
            "http://localhost:8081", "http://127.0.0.1:8081",
        ])
    origins = list(dict.fromkeys(origins))
    if "*" in origins:
        raise RuntimeError("CORS_ORIGINS cannot contain wildcard when credentials are enabled")
    return origins


CORS_ORIGINS = _cors_origins(
    os.getenv("ENV", "development"),
    os.getenv("CORS_ORIGINS"),
    os.getenv("FRONTEND_URL"),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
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
    return {"status": "ok"}


def _require_matching_migration_heads(actual_heads, expected_heads):
    if set(actual_heads) != set(expected_heads):
        raise RuntimeError("Database migrations are not at the application head")


def _check_database_schema(connection):
    """Fail readiness when PostgreSQL has not received the app's forward migrations."""
    if connection.dialect.name != "postgresql":
        return

    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "alembic")
    )
    expected_heads = ScriptDirectory.from_config(config).get_heads()
    actual_heads = MigrationContext.configure(connection).get_current_heads()
    _require_matching_migration_heads(actual_heads, expected_heads)

    from api.database import Base
    from api import models  # register all model tables on Base
    from api.deployment_config import schema_gaps
    required_columns = {name: {column.name for column in table.columns}
                        for name, table in Base.metadata.tables.items()}
    required_columns["document_chunks"] = {
        "id", "user_id", "document_id", "page", "heading", "topic", "content", "embedding",
        "parent_section", "section_path", "content_type", "chunk_index",
    }
    absent, absent_columns = schema_gaps(required_columns, inspect(connection))
    if absent or absent_columns:
        raise RuntimeError("Database schema is missing application tables or columns")

    vector_backend = os.getenv("VECTOR_BACKEND", "chroma").lower()
    if vector_backend not in {"chroma", "pgvector"}:
        raise RuntimeError("VECTOR_BACKEND must be chroma or pgvector")
    if vector_backend == "pgvector":
        extension = connection.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        ).first()
        vector_type = connection.execute(text("""
            SELECT format_type(attribute.atttypid, attribute.atttypmod)
            FROM pg_attribute AS attribute
            JOIN pg_class AS relation ON relation.oid = attribute.attrelid
            JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
            WHERE namespace.nspname = current_schema()
              AND relation.relname = 'document_chunks'
              AND attribute.attname = 'embedding'
              AND NOT attribute.attisdropped
        """)).scalar()
        if extension is None or vector_type != "vector(384)":
            raise RuntimeError("pgvector is missing or has an incompatible embedding column")


@app.get("/ready")
def ready():
    try:
        from api.database import engine
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            _check_database_schema(connection)
        return {"status": "ready"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database is not ready")
