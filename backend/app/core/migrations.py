"""
migrations.py - Applies the Alembic schema migrations in backend/migrations/.

Every way the backend starts (the FastAPI lifespan, the Docker entrypoint, the demo seeder) calls
upgrade_database(), so a deployment's schema always matches the code it runs. Changing a model means adding a
migration: `alembic revision --autogenerate -m "..."` from backend/, then review the generated file by hand.
"""

import logging
import threading
from pathlib import Path
from typing import Optional

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.database import Base, engine as default_engine
from app.core.logging import logger

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Alembic keeps its running context in module globals, so one migration at a time per process. Separate
# processes (server workers) are serialised by the PostgreSQL advisory lock in migrations/env.py.
_process_lock = threading.Lock()

# Inside the app, one line per start-up (below) is enough; Alembic's own INFO lines repeat on every check.
# The `alembic` command line configures its logging separately, from alembic.ini.
logging.getLogger("alembic").setLevel(logging.WARNING)


def alembic_config(connection=None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["embedded"] = True          # keep the app's logging configuration
    if connection is not None:
        cfg.attributes["connection"] = connection
    return cfg


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def _known(revision: str) -> bool:
    try:
        return ScriptDirectory.from_config(alembic_config()).get_revision(revision) is not None
    except Exception:       # alembic.util.CommandError: "Can't locate revision"
        return False


def current_revision(bind: Optional[Engine] = None) -> Optional[str]:
    with (bind or default_engine).connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def upgrade_database(bind: Optional[Engine] = None) -> None:
    """Brings the database to the newest revision. Safe to call from several processes at once.

    A database at a revision this code does not know was migrated by a newer release, so this is a rollback.
    Migrations only add (see DEPLOYMENT.md), so the older code runs against the newer schema; nothing is changed.
    """
    bind = bind or default_engine
    with _process_lock, bind.begin() as conn:
        before = MigrationContext.configure(conn).get_current_revision()
        if before is not None and not _known(before):
            logger.warning(f"Database is at revision {before}, newer than this release knows (rollback?). "
                           "Leaving the schema as it is.")
            return
        command.upgrade(alembic_config(conn), "head")
        after = MigrationContext.configure(conn).get_current_revision()
    if before != after:
        logger.info(f"Database schema migrated: {before or 'none'} -> {after}")
    else:
        logger.info(f"Database schema up to date ({after}).")


def reset_database(bind: Optional[Engine] = None) -> None:
    """DEMO DATABASES ONLY: drops every table, including Alembic's record, then migrates from scratch."""
    bind = bind or default_engine
    import app.models  # noqa: F401  (every table registered, so drop_all reaches them all)

    Base.metadata.drop_all(bind=bind)
    with bind.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    upgrade_database(bind)
