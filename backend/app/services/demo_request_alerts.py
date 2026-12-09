"""
demo_request_alerts.py - Email the team when someone asks for the demo (Dec 2026, Track A: Manthan Nimodiya)

Sent after the response (a FastAPI background task), so a slow or failing mail server never delays the visitor.
Reply-To is the visitor, so answering the alert answers them.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import formataddr
from typing import List, Optional
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.models.demo_request import AREA_TITLES, ExploreArea
from app.services import mailer


@dataclass(frozen=True)
class DemoRequestAlert:
    """A copy of the saved request, so the background task needs no database session."""
    full_name: str
    email: str
    phone: str
    company: Optional[str]
    created_at: datetime
    explore_areas: List[str] = field(default_factory=list)


def compose(alert: DemoRequestAlert) -> tuple[str, str]:
    """The subject and plain-text body of the alert."""
    who = f"{alert.full_name} ({alert.company})" if alert.company else alert.full_name
    areas = ", ".join(AREA_TITLES.get(ExploreArea(a), a) for a in alert.explore_areas) or "No preference"
    created = alert.created_at if alert.created_at.tzinfo else alert.created_at.replace(tzinfo=timezone.utc)  # SQLite
    received = created.astimezone(ZoneInfo(settings.OPERATING_TIMEZONE)).strftime("%d %b %Y, %I:%M %p %Z")
    site = settings.PUBLIC_SITE_URL.rstrip("/")
    body = "\n".join([
        "Someone just opened the FleetOps demo from the website.",
        "",
        f"Name:           {alert.full_name}",
        f"Email:          {alert.email}",
        f"Phone:          {alert.phone}",
        f"Company:        {alert.company or '-'}",
        f"Interested in:  {areas}",
        f"Received:       {received}",
        "",
        "Reply to this email to write to them directly. They agreed to be contacted about this demo only.",
        "",
        f"All requests: {site}/login, then Governance > Demo requests (sign in with your own admin account).",
    ])
    return f"New demo request: {who}", body


def send_alert(alert: DemoRequestAlert) -> bool:
    if not settings.DEMO_REQUEST_NOTIFY_TO:
        return False
    subject, body = compose(alert)
    return mailer.send(settings.DEMO_REQUEST_NOTIFY_TO, subject, body,
                       reply_to=formataddr((alert.full_name, alert.email)))
