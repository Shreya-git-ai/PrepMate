"""
Database connection setup.

DATABASE_URL .env se aayega:
  local dev  -> postgresql://user:pass@localhost:5432/prepmate
  production -> Render ka managed Postgres URL

get_db()---FastAPI dependency hai — returns new session per request and closes once done
database.py → DB setup + shared Base

"""

import os
from pathlib import Path

from dotenv import load_dotenv
# SQLAlchemy must be installed in the selected Python environment:
#   pip install sqlalchemy psycopg2-binary
from sqlalchemy import create_engine  # pyright: ignore[reportMissingImports]
from sqlalchemy.orm import sessionmaker, declarative_base  # pyright: ignore[reportMissingImports]
from sqlalchemy.exc import OperationalError
import time

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError(
        "DATABASE_URL missing. add in .env, e.g.\n"
        "DATABASE_URL=postgresql://postgres:password@localhost:5432/prepmate"
    )

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
_engine_url = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
_pool_options = ({"pool_pre_ping": True, "pool_size": 3, "max_overflow": 1, "pool_recycle": 300,
                  "connect_args": {"connect_timeout": 5}} if _engine_url.startswith("postgresql") else {})
engine = create_engine(_engine_url, **_pool_options)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def get_db():
    """FastAPI dependency — Depends(get_db) routes mein use hoga."""
    db = SessionLocal()
    try:
        if engine.dialect.name == "postgresql":
            for attempt in range(2):
                try:
                    db.execute(__import__("sqlalchemy").text("SELECT 1"))
                    break
                except OperationalError:
                    db.rollback()
                    if attempt:
                        raise
                    time.sleep(0.25)
        yield db
    finally:
        db.close()
