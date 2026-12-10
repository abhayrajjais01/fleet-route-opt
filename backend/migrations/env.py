"""
Alembic environment for the FleetOps backend.

Runs against the app's own engine (DATABASE_URL from settings), or against a connection handed in by
app.core.migrations (start-up, demo reset and tests). On PostgreSQL a transaction-scoped advisory lock makes
concurrent server processes take turns: the first applies the migrations, the rest find nothing left to do.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import text

import app.models  # noqa: F401  (registers every table with Base.metadata, for autogenerate)
from app.core.database import Base, db_url, engine

config = context.config
target_metadata = Base.metadata

# Same key space as app.services.demo_data's seeding lock, different number.
MIGRATION_LOCK_KEY = 7260416

# The command line gets Alembic's own log format; inside the app the app's logging setup stays untouched.
if config.config_file_name and not config.attributes.get("embedded"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def _configure(dialect: str, **kwargs) -> None:
    context.configure(
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        render_as_batch=dialect == "sqlite",   # SQLite cannot ALTER most things; batch mode rebuilds the table
        **kwargs,
    )


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it (for review by a DBA)."""
    _configure(db_url.partition(":")[0].partition("+")[0], url=db_url, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def _run_with(connection) -> None:
    _configure(connection.dialect.name, connection=connection)
    with context.begin_transaction():
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": MIGRATION_LOCK_KEY})
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run_with(connection)
        return
    with engine.connect() as conn:
        _run_with(conn)
        conn.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
