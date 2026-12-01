"""
geo.py - Address search (Track A)

GET /geo/search?q=...   for the people who add hubs and shipments: up to five matching places in the service
                        area, each with a label and coordinates. 503 when the geocoder is unavailable.
"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.sanitize import clean_text
from app.core.security import require_roles
from app.models.user import User, UserRole
from app.services import geocoding

router = APIRouter()
EDITORS = require_roles([UserRole.ADMIN, UserRole.FLEET_MANAGER, UserRole.DISPATCHER])


class PlaceOut(BaseModel):
    label: str
    latitude: float
    longitude: float


@router.get("/search", response_model=List[PlaceOut], summary="Find coordinates for an address")
def search_address(q: str = Query(..., min_length=3, max_length=200, description="Address or place name"),
                   limit: int = Query(5, ge=1, le=10), _: User = Depends(EDITORS)):
    query = clean_text(q)
    if len(query) < 3:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Type at least 3 characters of the address.")
    try:
        places = geocoding.search(query, limit)
    except geocoding.GeocoderUnavailable:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Address search isn't available right now. Drop the pin on the map instead.")
    return [PlaceOut(label=p.label, latitude=p.latitude, longitude=p.longitude) for p in places]
