"""
trip_log.py - Records what actually happened on a trip (Track A)

Called by the transit state machine inside the same transaction as each status change, so a recorded event exists
if and only if the change was committed. Reports build real trips from these rows (analytics/recorded_history.py).
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.models.fleet import Driver
from app.models.shipment import Shipment
from app.models.tracking import TripEvent, TripEventKind


def record(db: Session, shipment: Shipment, kind: TripEventKind, latitude: Optional[float] = None,
           longitude: Optional[float] = None, minutes: Optional[float] = None, note: Optional[str] = None) -> TripEvent:
    driver = (db.query(Driver).filter(Driver.current_vehicle_id == shipment.assigned_vehicle_id).first()
              if shipment.assigned_vehicle_id else None)
    event = TripEvent(shipment_id=shipment.id, vehicle_id=shipment.assigned_vehicle_id, driver_id=driver.id if driver else None,
                      kind=kind, latitude=latitude, longitude=longitude, minutes=minutes, note=(note or None) and note[:255])
    db.add(event)
    return event
