"""
clock.py - The business day (Track A)

Dates the business sees (yesterday's report, today's manifest, file names) are dates in the operating time zone
(India), not the server's. Servers run on UTC, so from 00:00 to 05:30 IST date.today() is still the previous day.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings


def operating_today() -> date:
    """Today's date where the fleet operates (settings.OPERATING_TIMEZONE)."""
    return datetime.now(ZoneInfo(settings.OPERATING_TIMEZONE)).date()
