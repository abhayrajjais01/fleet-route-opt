"""
demo_request.py - Visitor requests to explore the FleetOps demo (Dec 2026, Track A: Manthan Nimodiya)

The public site's "Explore demo" form stores one row per request: who asked, how to reach them and which parts of
the product they want to see (none, one or several). Only the fields the visitor typed are kept (no IP address or
browser fingerprint).
Rows are read by real administrators only; the shared demo accounts cannot list them (see api/v1/demo_requests.py).
Rows are deleted after DEMO_REQUEST_RETENTION_DAYS (12 months by default), as the public privacy notice says.
"""

import enum

from sqlalchemy import JSON, Boolean, Column, String

from app.core.database import Base
from app.models.base import TimestampMixin


class ExploreArea(str, enum.Enum):
    ROUTES = "ROUTES"            # Route Planner
    TRACKING = "TRACKING"        # Live Tracking
    COMPLIANCE = "COMPLIANCE"    # Safety checks and policy search
    AI_AGENT = "AI_AGENT"        # AI Command / Optimization Agent
    DRIVER_APP = "DRIVER_APP"    # Mobile driver view
    REPORTS = "REPORTS"          # Reports and KPIs


# The names the public form shows (frontend/src/lib/demoRequest.ts), for emails to the team.
AREA_TITLES = {
    ExploreArea.ROUTES: "Route planning",
    ExploreArea.TRACKING: "Live tracking",
    ExploreArea.COMPLIANCE: "Safety & compliance",
    ExploreArea.AI_AGENT: "AI dispatch agent",
    ExploreArea.DRIVER_APP: "Driver app",
    ExploreArea.REPORTS: "Reports & KPIs",
}


class DemoRequest(Base, TimestampMixin):
    __tablename__ = "demo_requests"

    full_name = Column(String(100), nullable=False)
    email = Column(String(255), nullable=False, index=True)
    phone = Column(String(20), nullable=False)
    company = Column(String(120), nullable=True)
    explore_areas = Column(JSON, nullable=False, default=list)   # ExploreArea values, in the order picked; [] = no preference
    consent = Column(Boolean, nullable=False, default=False)

    def __repr__(self) -> str:
        return f"<DemoRequest id={self.id} areas={self.explore_areas}>"
