"""The demo network and its working day must be internally consistent: every status follows from what happened."""
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app.core.service_area import outside_reason
from app.models.audit import AuditLog
from app.models.delivery import DeliveryProof
from app.models.fleet import Driver, DriverStatus, Hub, Vehicle, VehicleStatus
from app.models.shipment import Shipment, ShipmentStatus
from app.models.tracking import TripEvent, TripEventKind
from app.services import demo_data
from app.services.analytics.recorded_history import recorded_trips
from tests.conftest import TestingSessionLocal, engine

IST = ZoneInfo("Asia/Kolkata")
NOON = datetime(2026, 11, 30, 12, 0, tzinfo=IST)


@pytest.fixture
def db():
    played = demo_data.seed(session_factory=TestingSessionLocal, bind=engine, now=NOON)
    assert played
    s = TestingSessionLocal()
    yield s
    s.close()


def test_story_day_is_never_in_the_future():
    assert demo_data.story_day(datetime(2026, 11, 30, 12, 0, tzinfo=IST)).isoformat() == "2026-11-30"
    assert demo_data.story_day(datetime(2026, 11, 30, 8, 0, tzinfo=IST)).isoformat() == "2026-11-29"


def test_statuses_follow_from_what_happened(db):
    by_tn = {s.tracking_number: s for s in db.query(Shipment).all()}
    status = {tn: s.status for tn, s in by_tn.items()}
    assert {tn for tn, st in status.items() if st == ShipmentStatus.DELIVERED} == {"SHP-001-MUM", "SHP-002-MUM", "SHP-006-NV", "SHP-007-NV", "SHP-009-MUM"}
    assert status["SHP-005-MUM"] == ShipmentStatus.FAILED
    assert {tn for tn, st in status.items() if st == ShipmentStatus.IN_TRANSIT} == {"SHP-008-NV", "SHP-010-MUM", "SHP-011-MUM"}
    assert {tn for tn, st in status.items() if st == ShipmentStatus.ASSIGNED} == {"SHP-012-NV", "SHP-013-NV"}
    assert {tn for tn, st in status.items() if st == ShipmentStatus.UNASSIGNED} == {"SHP-003-NV", "SHP-004-PNQ", "SHP-014-PNQ"}

    vehicles = {v.plate_number: v for v in db.query(Vehicle).all()}
    drivers = {d.full_name: d for d in db.query(Driver).all()}
    for plate in ("MH-02-EE-1001", "MH-04-AB-2045", "MH-01-EV-8822"):
        assert vehicles[plate].current_status == VehicleStatus.IN_TRANSIT
    for name in ("Rajesh Kumar", "Vikramjit Singh", "Priya Mehta"):
        assert drivers[name].status == DriverStatus.ON_TRIP
    # The afternoon truck is planned but still at the depot, with its driver.
    assert vehicles["MH-43-BX-3310"].current_status == VehicleStatus.AVAILABLE
    assert drivers["Imran Shaikh"].current_vehicle_id == vehicles["MH-43-BX-3310"].id and drivers["Imran Shaikh"].status == DriverStatus.ON_DUTY
    # Maintenance: no orders, no driver.
    semi = vehicles["MH-12-QQ-4001"]
    assert semi.current_status == VehicleStatus.MAINTENANCE
    assert not db.query(Shipment).filter(Shipment.assigned_vehicle_id == semi.id).count()
    assert not db.query(Driver).filter(Driver.current_vehicle_id == semi.id).count()


def test_every_active_order_has_a_truck_and_driver_and_fits(db):
    load = defaultdict(float)
    for s in db.query(Shipment).filter(Shipment.status.in_([ShipmentStatus.ASSIGNED, ShipmentStatus.IN_TRANSIT, ShipmentStatus.ARRIVED])).all():
        v = db.get(Vehicle, s.assigned_vehicle_id)
        assert v is not None and v.assigned_hub_id == s.hub_id
        crew = db.query(Driver).filter(Driver.current_vehicle_id == v.id).all()
        assert crew, f"{s.tracking_number} is on {v.plate_number}, which has no driver"
        if s.status == ShipmentStatus.IN_TRANSIT:
            assert v.current_status == VehicleStatus.IN_TRANSIT and all(d.status == DriverStatus.ON_TRIP for d in crew)
        load[v.id] += s.weight_kg
    for vid, kg in load.items():
        assert kg <= db.get(Vehicle, vid).max_payload_kg


def test_deliveries_have_proof_and_a_recorded_trip(db):
    for s in db.query(Shipment).filter(Shipment.status == ShipmentStatus.DELIVERED).all():
        assert db.query(DeliveryProof).filter(DeliveryProof.shipment_id == s.id).count() == 1
        kinds = [e.kind for e in db.query(TripEvent).filter(TripEvent.shipment_id == s.id).order_by(TripEvent.at).all()]
        assert kinds == [TripEventKind.DEPART, TripEventKind.ARRIVE, TripEventKind.DELIVER]
    failed = db.query(Shipment).filter(Shipment.tracking_number == "SHP-005-MUM").one()
    fail_events = db.query(TripEvent).filter(TripEvent.shipment_id == failed.id, TripEvent.kind == TripEventKind.FAIL).all()
    assert len(fail_events) == 1 and fail_events[0].note == "ACCESS_RESTRICTED"


def test_times_tell_the_same_story_everywhere(db):
    """Trip events, proofs and audit entries carry the story's times, and arrivals are inside the delivery windows."""
    day = NOON.date()
    for e in db.query(TripEvent).all():
        local = e.at.replace(tzinfo=timezone.utc).astimezone(IST) if e.at.tzinfo is None else e.at.astimezone(IST)
        assert local.date() == day and 8 <= local.hour < 11
        if e.kind == TripEventKind.ARRIVE:
            s = db.get(Shipment, e.shipment_id)
            assert s.time_window_start <= local.strftime("%H:%M") <= s.time_window_end
    for p in db.query(DeliveryProof).all():
        stamp = p.created_at if p.created_at.tzinfo else p.created_at.replace(tzinfo=timezone.utc)
        assert stamp.astimezone(IST).date() == day
    assert all((a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)).astimezone(IST).date() == day
               for a in db.query(AuditLog).all())


def test_hazmat_and_locations(db):
    hazmat = db.query(Shipment).filter(Shipment.hazard_class.isnot(None)).all()
    assert [s.tracking_number for s in hazmat] == ["SHP-003-NV"] and hazmat[0].status == ShipmentStatus.UNASSIGNED
    # Someone endorsed is on duty at that hub to take it.
    assert db.query(Driver).filter(Driver.assigned_hub_id == hazmat[0].hub_id, Driver.hazmat_endorsed.is_(True),
                                   Driver.status == DriverStatus.ON_DUTY, Driver.current_vehicle_id.is_(None)).count() >= 1
    for h in db.query(Hub).all():
        assert outside_reason(h.latitude, h.longitude) is None
    for s in db.query(Shipment).all():
        assert outside_reason(s.latitude, s.longitude) is None


def test_reports_see_the_morning_as_three_recorded_trips(db):
    trips = recorded_trips(db, 1, NOON.date())
    assert sorted(t.vehicle_id for t in trips) == ["MH-01-EV-8822", "MH-02-EE-1001", "MH-04-AB-2045"]
    assert sum(len(t.stops) for t in trips) == 6 and sum(s.delivered for t in trips for s in t.stops) == 5


def test_seeding_again_changes_nothing(db):
    counts = (db.query(Shipment).count(), db.query(TripEvent).count(), db.query(AuditLog).count(), db.query(Driver).count())
    assert demo_data.seed(session_factory=TestingSessionLocal, bind=engine, now=NOON) is False
    db.expire_all()
    assert (db.query(Shipment).count(), db.query(TripEvent).count(), db.query(AuditLog).count(), db.query(Driver).count()) == counts
