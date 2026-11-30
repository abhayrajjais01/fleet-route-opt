"""
tracking.py - Live GPS from the driver app (Track A)

- POST /tracking/location   the signed-in driver's phone shares its position while on a trip (opt-in in the app).
                            Pings closer together than GPS_MIN_INTERVAL_S are dropped; fixes worse than 500 m, from
                            the future or older than an hour are refused.
- GET  /tracking/live       dispatchers: the latest fresh position of every vehicle (age in seconds included).

Positions belong to the driver's current vehicle, so a driver can only move the truck they are assigned to.
"""

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import require_roles
from app.models.fleet import Vehicle
from app.models.tracking import VehicleLocation
from app.models.user import User, UserRole
from app.services.transit_fsm import driver_for_user

router = APIRouter()
DISPATCH_ROLES = require_roles([UserRole.ADMIN, UserRole.FLEET_MANAGER, UserRole.DISPATCHER])
MAX_ACCURACY_M = 500.0
RETENTION_DAYS = 30


class LocationPing(BaseModel):
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    accuracy_m: Optional[float] = Field(None, ge=0)
    speed_kmh: Optional[float] = Field(None, ge=0, le=200)
    heading: Optional[float] = Field(None, ge=0, lt=360)
    recorded_at: Optional[datetime] = Field(None, description="When the phone took the fix (UTC). Defaults to now.")


class PingResult(BaseModel):
    stored: bool
    vehicle_id: int
    reason: Optional[str] = None


class LivePosition(BaseModel):
    vehicle_id: int
    plate_number: str
    latitude: float
    longitude: float
    accuracy_m: Optional[float]
    speed_kmh: Optional[float]
    heading: Optional[float]
    recorded_at: datetime
    age_s: int


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


@router.post("/location", response_model=PingResult, summary="Share the driver's current position")
def share_location(ping: LocationPing, db: Session = Depends(get_db), user: User = Depends(require_roles([UserRole.DRIVER]))):
    driver = driver_for_user(db, user)
    if not driver:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No driver profile is linked to this account.")
    if not driver.current_vehicle_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You are not assigned to a vehicle, so there is nothing to track.")
    now = datetime.now(timezone.utc)
    at = _aware(ping.recorded_at) if ping.recorded_at else now
    if at > now + timedelta(minutes=2) or at < now - timedelta(hours=1):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The position's time is not current; check the phone's clock.")
    if ping.accuracy_m is not None and ping.accuracy_m > MAX_ACCURACY_M:
        return PingResult(stored=False, vehicle_id=driver.current_vehicle_id, reason=f"accuracy {ping.accuracy_m:.0f} m is too low to show")

    last = (db.query(VehicleLocation).filter(VehicleLocation.vehicle_id == driver.current_vehicle_id)
            .order_by(VehicleLocation.recorded_at.desc()).first())
    if last and (at - _aware(last.recorded_at)).total_seconds() < settings.GPS_MIN_INTERVAL_S:
        return PingResult(stored=False, vehicle_id=driver.current_vehicle_id, reason="too soon after the last position")

    db.add(VehicleLocation(vehicle_id=driver.current_vehicle_id, driver_id=driver.id, latitude=ping.latitude, longitude=ping.longitude,
                           accuracy_m=ping.accuracy_m, speed_kmh=ping.speed_kmh, heading=ping.heading, recorded_at=at))
    # Keep the table bounded: positions older than the retention window are not needed by any report.
    db.query(VehicleLocation).filter(VehicleLocation.recorded_at < now - timedelta(days=RETENTION_DAYS)).delete(synchronize_session=False)
    db.commit()
    return PingResult(stored=True, vehicle_id=driver.current_vehicle_id)


@router.get("/live", response_model=List[LivePosition], summary="Latest live position of every vehicle")
def live_positions(max_age_min: int = Query(None, ge=1, le=120), db: Session = Depends(get_db), _: User = Depends(DISPATCH_ROLES)):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=max_age_min or settings.GPS_FRESH_MINUTES)
    latest = (db.query(VehicleLocation.vehicle_id, func.max(VehicleLocation.recorded_at).label("at"))
              .filter(VehicleLocation.recorded_at >= cutoff).group_by(VehicleLocation.vehicle_id).subquery())
    rows = (db.query(VehicleLocation, Vehicle.plate_number)
            .join(latest, (VehicleLocation.vehicle_id == latest.c.vehicle_id) & (VehicleLocation.recorded_at == latest.c.at))
            .join(Vehicle, Vehicle.id == VehicleLocation.vehicle_id).all())
    return [LivePosition(vehicle_id=loc.vehicle_id, plate_number=plate, latitude=loc.latitude, longitude=loc.longitude,
                         accuracy_m=loc.accuracy_m, speed_kmh=loc.speed_kmh, heading=loc.heading, recorded_at=_aware(loc.recorded_at),
                         age_s=int((now - _aware(loc.recorded_at)).total_seconds())) for loc, plate in rows]
