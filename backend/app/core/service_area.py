"""
service_area.py - Where hubs and delivery points may be (Track A)

Hubs and shipments are planned on real roads, so a point outside the operating country is a data-entry mistake
(swapped latitude/longitude, a dropped minus sign, a typo), not a delivery. Left in, it turns a city trip into a
"560-hour" route. Every create and edit of a hub or shipment is checked here, with a message that says what is
probably wrong. The bounds are a simple box around mainland India and its islands, configurable in settings.
"""

from typing import Optional

from fastapi import HTTPException, status

from app.core.config import settings


def _inside(lat: float, lon: float) -> bool:
    s, n, w, e = settings.SERVICE_AREA_BOUNDS
    return s <= lat <= n and w <= lon <= e


def outside_reason(lat: Optional[float], lon: Optional[float], what: str = "This location") -> Optional[str]:
    """None when the point is inside the service area, otherwise a message saying what is probably wrong."""
    if lat is None or lon is None:
        return None
    if _inside(lat, lon):
        return None
    where = f"({lat:.4f}, {lon:.4f})"
    if _inside(lon, lat):
        return f"{what} {where} is outside {settings.SERVICE_AREA_NAME}: latitude and longitude look swapped."
    return (f"{what} {where} is outside {settings.SERVICE_AREA_NAME}. Search the address or drop the pin on the map "
            f"instead of typing coordinates.")


def require_inside(lat: Optional[float], lon: Optional[float], what: str = "This location") -> None:
    reason = outside_reason(lat, lon, what)
    if reason:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=reason)
