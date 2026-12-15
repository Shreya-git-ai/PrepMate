"""Deployment configuration validation without exposing connection secrets."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping

from sqlalchemy.engine import make_url


def _canonical_host(host: str | None) -> str | None:
    if host is None:
        return None
    # Neon pooled and direct endpoints name the same compute endpoint this way.
    return re.sub(r"-pooler(?=\.)", "", host, count=1, flags=re.IGNORECASE)


def database_targets_match(database_url: str, alembic_url: str) -> bool:
    """Compare logical PostgreSQL targets; credentials are never compared/logged."""
    try:
        app = make_url(database_url)
        migration = make_url(alembic_url)
    except Exception:
        return False
    return (
        app.get_backend_name() == migration.get_backend_name() == "postgresql"
        and _canonical_host(app.host) == _canonical_host(migration.host)
        and (app.port or 5432) == (migration.port or 5432)
        and app.database == migration.database
        and app.username == migration.username
    )


def schema_gaps(required_columns: Mapping[str, set[str]], inspector) -> tuple[list[str], dict[str, list[str]]]:
    """Return missing table names and columns without querying application data."""
    present = set(inspector.get_table_names())
    missing_tables = sorted(set(required_columns) - present)
    missing_columns = {
        table: sorted(columns - {column["name"] for column in inspector.get_columns(table)})
        for table, columns in required_columns.items() if table in present
    }
    return missing_tables, {table: cols for table, cols in missing_columns.items() if cols}


def validate_production_environment(env: Mapping[str, str] | None = None) -> list[str]:
    """Return safe validation messages; raises ValueError for invalid settings."""
    values = env if env is not None else os.environ
    required = (
        "DATABASE_URL", "ALEMBIC_DATABASE_URL", "DATABASE_TARGET_ID", "SECRET_KEY",
        "GROQ_API_KEY", "CORS_ORIGINS", "VECTOR_BACKEND", "EMBEDDING_BACKEND",
    )
    missing = [name for name in required if not values.get(name, "").strip()]
    if missing:
        raise ValueError("Missing required production environment variables: " + ", ".join(missing))
    secret = values["SECRET_KEY"].strip()
    if len(secret) < 32 or secret.lower() in {
        "secret", "changeme", "replace-with-a-long-random-secret", "your-secret-key"
    }:
        raise ValueError("SECRET_KEY must be a non-default value of at least 32 characters")
    if values["GROQ_API_KEY"].strip().lower() in {"dummy", "your_groq_api_key_here"}:
        raise ValueError("GROQ_API_KEY is a placeholder")
    if not database_targets_match(values["DATABASE_URL"], values["ALEMBIC_DATABASE_URL"]):
        raise ValueError("DATABASE_URL and ALEMBIC_DATABASE_URL do not identify the same PostgreSQL database")
    if values["VECTOR_BACKEND"].lower() != "pgvector":
        raise ValueError("Production VECTOR_BACKEND must be pgvector")
    if values["EMBEDDING_BACKEND"].lower() not in {"fastembed", "sentence_transformers"}:
        raise ValueError("EMBEDDING_BACKEND must be fastembed or sentence_transformers")
    origins = [item.strip() for item in values["CORS_ORIGINS"].split(",") if item.strip()]
    if not origins or "*" in origins:
        raise ValueError("CORS_ORIGINS must contain explicit frontend origins and cannot use '*'")
    return ["production environment variables present", "database URL targets match", "production backends configured"]
