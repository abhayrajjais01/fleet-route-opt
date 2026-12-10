"""
docker_entrypoint.py - Container start-up for the backend image (Week 16).

1. Waits for the database to accept connections (PostgreSQL starts slower than the API container).
2. Applies the Alembic migrations (the app also checks at start-up; by then there is nothing left to do).
3. (Demo data is seeded by the app at start-up when SEED_DEMO_DATA is set.)
4. Execs uvicorn on $PORT, so signals go straight to the server.
"""

import os
import sys
import time

from app.core.database import check_database_connection
from app.core.logging import logger
from app.core.migrations import upgrade_database


def wait_for_database(timeout_s: int = 60) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        status = check_database_connection()
        if status.get("status") == "healthy":
            logger.info(f"Database ready ({status.get('dialect')}).")
            return
        if time.monotonic() > deadline:
            logger.error(f"Database not reachable after {timeout_s}s: {status.get('error')}")
            sys.exit(1)
        time.sleep(2)


def main() -> None:
    wait_for_database(int(os.environ.get("DB_WAIT_SECONDS", "60")))
    upgrade_database()
    # Demo data (SEED_DEMO_DATA) is seeded by the app itself at start-up, so it also works without this image.
    port = os.environ.get("PORT", "8000")
    workers = os.environ.get("WEB_CONCURRENCY", "2")
    os.execvp("uvicorn", ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", port, "--workers", workers, "--proxy-headers",
                            "--no-server-header"])   # Week 14 hardening: do not advertise the server software


if __name__ == "__main__":
    main()
