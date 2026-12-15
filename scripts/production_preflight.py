"""Read-only production database preflight. Never run migrations from this tool."""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import inspect, text
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-target", required=True,
                        help="Exact DATABASE_TARGET_ID value, to guard against accidental target selection")
    args = parser.parse_args()
    if os.getenv("ENV", "").lower() != "production":
        print("FAIL: ENV must be production; refusing to connect")
        return 2
    if args.expected_target != os.getenv("DATABASE_TARGET_ID", ""):
        print("FAIL: --expected-target does not match DATABASE_TARGET_ID; refusing to connect")
        return 2
    from api.deployment_config import validate_production_environment, schema_gaps
    try:
        validate_production_environment()
    except ValueError as exc:
        print(f"FAIL: {exc}")
        return 2
    from api.database import Base, engine
    from api import models  # register model metadata
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    expected = set(ScriptDirectory.from_config(cfg).get_heads())
    try:
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SELECT 1"))
            actual = set(MigrationContext.configure(connection).get_current_heads())
            inspector = inspect(connection)
            required = {name: {column.name for column in table.columns}
                        for name, table in Base.metadata.tables.items()}
            required["document_chunks"] = {
                "id", "user_id", "document_id", "page", "heading", "topic", "content", "embedding",
                "parent_section", "section_path", "content_type", "chunk_index",
            }
            missing_tables, missing_columns = schema_gaps(required, inspector)
            checks = [
                ("database connectivity", True),
                ("Alembic head", actual == expected),
                ("required tables", not missing_tables),
                ("required columns", not missing_columns),
            ]
            if os.getenv("VECTOR_BACKEND", "").lower() == "pgvector":
                ext = connection.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'")).first()
                vec = connection.execute(text("""
                    SELECT format_type(a.atttypid, a.atttypmod)
                    FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
                    WHERE c.relname='document_chunks' AND a.attname='embedding' AND NOT a.attisdropped
                """)).scalar()
                checks.extend([("pgvector extension", ext is not None), ("embedding dimensions (384)", vec == "vector(384)")])
        for name, passed in checks:
            print(f"{'PASS' if passed else 'FAIL'}: {name}")
        if actual != expected:
            print(f"  expected revision(s): {', '.join(sorted(expected)) or '(none)'}; actual revision(s): {', '.join(sorted(actual)) or '(none)'}")
        if missing_tables:
            print("  missing tables: " + ", ".join(missing_tables))
        for table, columns in missing_columns.items():
            print(f"  {table} missing columns: {', '.join(columns)}")
        return 0 if all(ok for _, ok in checks) else 1
    except Exception as exc:
        print(f"FAIL: database preflight error ({type(exc).__name__}); details withheld to avoid leaking connection data")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
