"""
request_timing.py - Where a request's time goes

  RequestTimingMiddleware  times every HTTP request and counts the SQL statements it ran. It adds a Server-Timing
                           header (Chrome DevTools shows it under Network > Timing), and logs any request slower than
                           SLOW_REQUEST_MS with its query count, so a slow screen points straight at its endpoint.

The query count comes from SQLAlchemy cursor events. Each request carries its own counter in a context variable;
FastAPI copies the context into the thread that runs a sync endpoint, so the endpoint's queries are counted there.
"""

from __future__ import annotations

import contextvars
import time
from typing import List, Optional

from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import logger

# [statements, seconds in the database] for the current request; None outside a request.
_db: contextvars.ContextVar[Optional[List[float]]] = contextvars.ContextVar("request_db_time", default=None)


def track_queries(engine=Engine) -> None:
    """Counts the statements of `engine`, or of every engine (the default: the app's and any test engine alike)."""
    if event.contains(engine, "before_cursor_execute", _start):
        return
    event.listen(engine, "before_cursor_execute", _start)
    event.listen(engine, "after_cursor_execute", _end)


def _start(conn, cursor, statement, parameters, context, executemany):
    conn.info["query_started"] = time.perf_counter()     # one statement at a time per connection; a failed one is overwritten


def _end(conn, cursor, statement, parameters, context, executemany):
    started = conn.info.pop("query_started", None)
    if started is None:
        return
    totals = _db.get()
    if totals is not None:
        totals[0] += 1
        totals[1] += time.perf_counter() - started


class RequestTimingMiddleware:
    def __init__(self, app: ASGIApp, slow_ms: float = 1000.0):
        self.app = app
        self.slow_ms = slow_ms

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        totals: List[float] = [0, 0.0]
        token = _db.set(totals)
        started = time.perf_counter()
        status = 500

        async def send_with_timing(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                total_ms = (time.perf_counter() - started) * 1000
                db_ms = totals[1] * 1000
                timing = f'db;dur={db_ms:.1f};desc="{int(totals[0])} queries", app;dur={total_ms - db_ms:.1f}'
                message = {**message, "headers": list(message.get("headers") or []) + [(b"server-timing", timing.encode())]}
            await send(message)

        try:
            await self.app(scope, receive, send_with_timing)
        finally:
            _db.reset(token)
            total_ms = (time.perf_counter() - started) * 1000
            if total_ms >= self.slow_ms:
                logger.warning(f"Slow request: {scope.get('method')} {scope.get('path')} -> {status} in {total_ms:.0f} ms "
                               f"({int(totals[0])} queries, {totals[1] * 1000:.0f} ms in the database)")
