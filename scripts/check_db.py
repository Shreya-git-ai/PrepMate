"""Check the configured database connection without exposing credentials."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def main() -> int:
    url = os.getenv("DATABASE_URL")
    if not url:
        print("DATABASE_URL is missing. Set it in .env (do not share the password).")
        return 2

    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        print("Database connection OK.")
        return 0
    except OperationalError as exc:
        original = getattr(exc, "orig", exc)
        code = getattr(original, "pgcode", None)
        diagnostic = str(original).lower()
        if code == "28P01" or "password authentication failed" in diagnostic:
            print("Database login failed: PostgreSQL rejected the password. Update DATABASE_URL in .env with the correct postgres password.")
        elif code == "3D000" or "database" in diagnostic and "does not exist" in diagnostic:
            print("Database is missing. Create the database named in DATABASE_URL (for example: createdb prepmate) or correct its name in .env.")
        elif any(fragment in diagnostic for fragment in ("connection refused", "could not connect", "server is not running", "no connection could be made")):
            print("PostgreSQL server is unavailable. Start the local PostgreSQL service and confirm it listens on localhost:5432.")
        else:
            print("Database connection failed. Check DATABASE_URL in .env and PostgreSQL logs; the password was not displayed.")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
