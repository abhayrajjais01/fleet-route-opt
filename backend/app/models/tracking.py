"""
tracking.py - Recorded trip events and vehicle positions (Track A)

TripEvent       one row per driver action on a shipment (depart, arrive, deliver, fail, delay, redispatch), written
                in the same transaction as the status change. Reports build real trips from these rows.
VehicleLocation GPS positions the driver app shares while on a trip. Live Tracking shows the latest one per vehicle;
                reports use the track to measure the distance actually driven.

Times are stored in UTC; reports convert to the operating time zone (settings.OPERATING_TIMEZONE).
"""

import enum

from sqlalchemy import Column, DateTime, Enum, Float, ForeignKey, Index, Integer, String

from app.core.database import Base
from app.models.base import utc_now


class TripEventKind(str, enum.Enum):
    DEPART = "DEPART"
    ARRIVE = "ARRIVE"
    DELIVER = "DELIVER"
    FAIL = "FAIL"
    DELAY = "DELAY"
    REDISPATCH = "REDISPATCH"


class TripEvent(Base):
    __tablename__ = "trip_events"

    id = Column(Integer, primary_key=True, index=True)
    shipment_id = Column(Integer, ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id", ondelete="SET NULL"), nullable=True)
    kind = Column(Enum(TripEventKind), nullable=False)
    at = Column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    minutes = Column(Float, nullable=True)            # DELAY: minutes reported
    note = Column(String(255), nullable=True)

    __table_args__ = (Index("ix_trip_events_vehicle_at", "vehicle_id", "at"),)


class VehicleLocation(Base):
    __tablename__ = "vehicle_locations"

    id = Column(Integer, primary_key=True, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False)
    driver_id = Column(Integer, ForeignKey("drivers.id", ondelete="SET NULL"), nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    accuracy_m = Column(Float, nullable=True)
    speed_kmh = Column(Float, nullable=True)
    heading = Column(Float, nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False)   # when the phone took the fix
    received_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (Index("ix_vehicle_locations_vehicle_time", "vehicle_id", "recorded_at"),)
