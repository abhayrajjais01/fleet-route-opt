"""
database.py - SQLAlchemy Database Connectivity & Session Management

This module sets up the relational database layer supporting both zero-config local development (SQLite)
and production enterprise cloud deployments (Supabase PostgreSQL / Render).
It exports the Base declarative class, SessionLocal factory, get_db() dependency, and health check utilities.
"""

from typing import Generator
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from app.core.config import settings
from app.core.logging import logger

def normalize_database_url(url: str) -> str:
    """
    Pins every PostgreSQL connection string to the psycopg2 driver installed via requirements.txt.

    Cloud providers hand out different schemes for the same database:
    - 'postgres://'            (Heroku / Render legacy)  -> rejected by SQLAlchemy 2.0+
    - 'postgresql+psycopg://'  (Supabase / psycopg 3)    -> needs the 'psycopg' package, which is not installed
    - 'postgresql://'          (standard)                -> psycopg2 by default
    Rewriting all of them to 'postgresql+psycopg2://' stops a provider's URL format from crashing startup.
    """
    scheme, sep, rest = url.partition("://")
    if sep and (scheme in ("postgres", "postgresql") or scheme.startswith("postgresql+")):
        return f"postgresql+psycopg2://{rest}"
    return url


db_url = normalize_database_url(settings.DATABASE_URL)

# Configure thread safety flags based on backend database engine:
# SQLite requires check_same_thread=False when handling multi-threaded FastAPI request workers
connect_args = {}
if db_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

# Create the primary SQLAlchemy Database Engine with pool_pre_ping enabled
# pool_pre_ping=True automatically tests connections before issuing queries, avoiding stale connection drops
engine = create_engine(
    db_url,
    connect_args=connect_args,
    echo=False,           # Set to True to print raw SQL statements during debugging
    pool_pre_ping=True,   # Automatic connection liveness validation
)

# SessionLocal: Factory class for generating isolated database sessions
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base: Declarative Base class from which all SQLAlchemy ORM models (User, Vehicle, Driver, Hub) inherit
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI Dependency: Yields a transactional database session per incoming HTTP request.
    Guarantees session cleanup (db.close()) when the request completes or raises an exception.
    
    Usage in FastAPI endpoints:
        @router.get("/vehicles")
        def list_vehicles(db: Session = Depends(get_db)):
            ...
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> dict:
    """
    Diagnostic & Readiness Probe Utility: Executes a lightweight query (SELECT 1)
    to verify live database connectivity and returns connection metadata.
    """
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            result.scalar()
            dialect = engine.dialect.name
            return {
                "status": "healthy",
                "dialect": dialect,
                "database_url": db_url.split("@")[-1] if "@" in db_url else db_url.split("///")[-1],
                "error": None
            }
    except Exception as e:
        logger.error(f"Database connection check failed: {e}")
        return {
            "status": "unhealthy",
            "dialect": engine.dialect.name if hasattr(engine, "dialect") else "unknown",
            "database_url": None,
            "error": str(e)
        }


def apply_database_migrations() -> None:
    """
    Idempotent schema migrations applied on application startup.
    For PostgreSQL deployments (Render / Supabase), alters existing ENUM types
    to include newly added Python enum members (such as 'ARRIVED' in shipmentstatus)
    that SQLAlchemy Base.metadata.create_all() does not modify on existing tables.
    """
    _add_missing_columns()
    _make_timestamps_tz_aware()
    _add_missing_indexes()

    if engine.dialect.name == "postgresql":
        try:
            with engine.connect() as conn:
                conn.execute(text("ALTER TYPE shipmentstatus ADD VALUE IF NOT EXISTS 'ARRIVED';"))
                conn.commit()
                logger.info("PostgreSQL enum migration: 'ARRIVED' registered in shipmentstatus enum.")
        except Exception as e:
            logger.warning(f"PostgreSQL enum migration notice: {e}")


# Columns added after the first release. create_all() creates missing tables but never
# alters existing ones, so these are added in place (works on SQLite and PostgreSQL).
_ADDED_COLUMNS = [
    ("drivers", "hazmat_endorsed", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("shipments", "hazard_class", "VARCHAR(10)"),
    ("users", "must_change_password", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("users", "token_version", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "reset_requested_at", "{timestamptz}"),
    ("shipments", "dispatch_time", "VARCHAR(5)"),
    ("shipments", "route_sequence", "INTEGER"),
    ("shipments", "delivery_code_nonce", "VARCHAR(32)"),
    ("shipments", "delivery_code_attempts", "INTEGER NOT NULL DEFAULT 0"),
]


# Columns the models declare DateTime(timezone=True) that an earlier migration added without a time zone.
# Indexes the models declare on tables that already existed without them (create_all() only indexes new tables).
# Named as SQLAlchemy names index=True columns, so a fresh database and an upgraded one end up the same.
_ADDED_INDEXES = [
    ("ix_drivers_user_id", "drivers", "user_id"),                         # which driver profile a login belongs to
    ("ix_drivers_current_vehicle_id", "drivers", "current_vehicle_id"),   # who drives a vehicle (every dispatch check)
]


def _add_missing_indexes() -> None:
    try:
        with engine.connect() as conn:
            for name, table, column in _ADDED_INDEXES:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({column})"))
            conn.commit()
    except Exception as e:
        logger.warning(f"Index migration notice: {e}")


_TZ_AWARE_COLUMNS = [("users", "reset_requested_at")]


def _make_timestamps_tz_aware() -> None:
    """
    PostgreSQL only (SQLite has no separate type). Converts these columns to TIMESTAMP WITH TIME ZONE, as a fresh
    database created by create_all() has them. Stored values are read as UTC: the app only ever writes UTC times.
    """
    if engine.dialect.name != "postgresql":
        return
    try:
        with engine.connect() as conn:
            for table, column in _TZ_AWARE_COLUMNS:
                kind = conn.execute(text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = :t AND column_name = :c"
                ), {"t": table, "c": column}).scalar()
                if kind == "timestamp without time zone":
                    conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE TIMESTAMP WITH TIME ZONE "
                                      f"USING {column} AT TIME ZONE 'UTC'"))
                    logger.info(f"Schema migration: {table}.{column} is now TIMESTAMP WITH TIME ZONE")
            conn.commit()
    except Exception as e:
        logger.warning(f"Time zone migration notice: {e}")


def _add_missing_columns() -> None:
    from sqlalchemy import inspect

    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        with engine.connect() as conn:
            for table, column, ddl in _ADDED_COLUMNS:
                if table not in tables:
                    continue
                existing = {c["name"] for c in inspector.get_columns(table)}
                if column not in existing:
                    # The type create_all() would use: DATETIME on SQLite, TIMESTAMP WITH TIME ZONE on PostgreSQL.
                    ddl = ddl.replace("{timestamptz}", "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "DATETIME")
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                    logger.info(f"Schema migration: added {table}.{column}")
            conn.commit()
    except Exception as e:
        logger.warning(f"Column migration notice: {e}")
