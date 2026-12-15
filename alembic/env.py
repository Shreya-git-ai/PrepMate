from logging.config import fileConfig
import os

from sqlalchemy import create_engine, pool
from alembic import context

from api.database import Base, DATABASE_URL
from api import models  # models register karne ke liye

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Alembic ko tumhare SQLAlchemy models ka metadata do
target_metadata = Base.metadata
MIGRATION_URL = os.getenv("ALEMBIC_DATABASE_URL", DATABASE_URL).replace("postgres://", "postgresql://", 1)
if os.getenv("ENV", "development").lower() == "production":
    from api.deployment_config import database_targets_match
    if not os.getenv("ALEMBIC_DATABASE_URL"):
        raise RuntimeError("ALEMBIC_DATABASE_URL must be explicitly configured in production")
    if not database_targets_match(DATABASE_URL, MIGRATION_URL):
        raise RuntimeError("DATABASE_URL and ALEMBIC_DATABASE_URL do not identify the same PostgreSQL database")
config.set_main_option("sqlalchemy.url", MIGRATION_URL.replace("%", "%%"))


def run_migrations_offline() -> None:
    context.configure(
        url=MIGRATION_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(
        MIGRATION_URL,
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
