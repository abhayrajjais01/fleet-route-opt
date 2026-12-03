"""Real trips from recorded driver actions, and live GPS from the driver app (Track A)."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.core.config import settings
from app.models.fleet import Driver, DriverStatus, Hub, Vehicle, VehicleStatus, VehicleType
from app.models.shipment import Shipment, ShipmentPriority, ShipmentStatus
from app.models.tracking import TripEvent, TripEventKind, VehicleLocation
from app.models.user import User, UserRole
from app.schemas.transit import TransitFailureReason
from app.services.analytics.recorded_history import choose_history, gps_km, recorded_trips
from app.services.transit_fsm import TransitFSMService
from tests.conftest import TestingSessionLocal, auth_headers

SIGNATURE = [[[0.1 + i * 0.02, 0.5 + (0.1 if i % 2 else -0.1)] for i in range(40)]]


def today_local():
    return datetime.now(ZoneInfo(settings.OPERATING_TIMEZONE)).date()


@pytest.fixture
def world(client):
    """Hub, a van with its driver (linked to a driver login), two assigned shipments, and an admin actor."""
    driver_headers = auth_headers(client, "gps-driver@fleetopt-tests.io", "DRIVER", "Rajesh Kumar")
    db = TestingSessionLocal()
    hub = Hub(name="Mumbai Central Depot", code="HUB-MUM-01", address="Andheri East", latitude=19.1136, longitude=72.8697,
              contact_phone="+91-22-2820-1100", operating_hours="06:00-22:00")
    db.add(hub); db.flush()
    van = Vehicle(name="Alpha Prime Van", plate_number="MH-02-EE-1001", vehicle_type=VehicleType.VAN, max_payload_kg=1500,
                  max_volume_m3=12, fuel_efficiency_kpl=14, current_status=VehicleStatus.AVAILABLE, assigned_hub_id=hub.id)
    db.add(van); db.flush()
    account = db.query(User).filter(User.email == "gps-driver@fleetopt-tests.io").one()
    drv = Driver(full_name="Rajesh Kumar", license_number="DL-14-2021-9988", phone_number="+91-98200-11223", status=DriverStatus.ON_DUTY,
                 assigned_hub_id=hub.id, current_vehicle_id=van.id, user_id=account.id)
    db.add(drv)
    ships = [Shipment(tracking_number=f"SHP-T{i}", customer_name=name, destination_address=addr, latitude=lat, longitude=lon,
                      weight_kg=200, volume_m3=1, time_window_start="08:00", time_window_end="23:59", priority=ShipmentPriority.STANDARD,
                      status=ShipmentStatus.ASSIGNED, hub_id=hub.id, assigned_vehicle_id=van.id)
             for i, (name, addr, lat, lon) in enumerate([("TCS", "Powai", 19.1176, 72.906), ("Myntra", "Bandra West", 19.0596, 72.8295)])]
    db.add_all(ships)
    admin = User(email="ops-admin@fleetopt-tests.io", hashed_password="x", full_name="Ops Admin", role=UserRole.ADMIN, is_active=True)
    db.add(admin); db.commit()
    ids = dict(van=van.id, driver=drv.id, ships=[s.id for s in ships], admin=admin.id)
    db.close()
    return ids, driver_headers


def run_trip(ids):
    db = TestingSessionLocal()
    admin = db.get(User, ids["admin"])
    a, b = ids["ships"]
    TransitFSMService.depart_shipment(db, a, admin)
    TransitFSMService.depart_shipment(db, b, admin)
    TransitFSMService.arrive_at_stop(db, a, admin, latitude=19.1176, longitude=72.906)
    TransitFSMService.deliver_shipment(db, a, "A. Rao", admin, signature=SIGNATURE)
    TransitFSMService.fail_delivery(db, b, TransitFailureReason.CONSIGNEE_UNAVAILABLE, "Nobody home", admin)
    db.close()


def test_every_driver_action_is_recorded_with_time(world):
    ids, _ = world
    run_trip(ids)
    db = TestingSessionLocal()
    kinds = [e.kind for e in db.query(TripEvent).order_by(TripEvent.id).all()]
    assert kinds == [TripEventKind.DEPART, TripEventKind.DEPART, TripEventKind.ARRIVE, TripEventKind.DELIVER, TripEventKind.FAIL]
    assert all(e.vehicle_id == ids["van"] and e.driver_id == ids["driver"] for e in db.query(TripEvent).all())
    db.close()


def test_recorded_trip_matches_what_happened(world):
    ids, _ = world
    run_trip(ids)
    db = TestingSessionLocal()
    trips = recorded_trips(db, 1, today_local())
    assert len(trips) == 1
    t = trips[0]
    assert t.vehicle_id == "MH-02-EE-1001" and t.driver == "Rajesh Kumar" and t.hub == "HUB-MUM-01"
    assert [s.customer for s in t.stops] == ["TCS", "Myntra"]                 # visit order = arrival order
    assert [s.delivered for s in t.stops] == [True, False]                    # FAIL counts as not delivered
    assert t.distance_km > 0 and t.duration_min > 0 and t.load_kg == 400
    db.close()


def test_gps_track_sets_the_distance_and_glitches_are_ignored():
    t0 = datetime(2026, 11, 30, 4, 0, tzinfo=timezone.utc)
    fixes = [(t0, 19.1136, 72.8697), (t0 + timedelta(minutes=10), 19.1176, 72.906),
             (t0 + timedelta(minutes=10, seconds=5), 18.5, 73.8),             # 100 km in 5 s: a glitch
             (t0 + timedelta(minutes=20), 19.0596, 72.8295)]
    km = gps_km(fixes)
    assert 3 < km < 15


def test_reports_switch_to_recorded_trips_and_say_so(world, client):
    ids, _ = world
    manager = auth_headers(client, "mgr-rec@fleetopt-tests.io", "FLEET_MANAGER")
    before = client.get("/api/v1/reports/metrics", params={"days": 7}, headers=manager).json()
    assert before["source_kind"] == "simulated"
    run_trip(ids)
    after = client.get("/api/v1/reports/metrics", params={"days": 7}, headers=manager).json()
    assert after["source_kind"] == "recorded" and after["source"].startswith("Recorded trips: 1 trip and 2 stops")
    assert after["kpis"]["stops"] == 2 and after["kpis"]["failed_pct"] == 50.0
    forced = client.get("/api/v1/reports/metrics", params={"days": 7, "source": "simulated"}, headers=manager).json()
    assert forced["source_kind"] == "simulated"
    assert client.get("/api/v1/reports/metrics", params={"source": "made-up"}, headers=manager).status_code == 422


def test_choose_history_without_records_falls_back_to_simulation():
    db = TestingSessionLocal()
    c = choose_history(db, 7)
    assert c.kind == "simulated" and "no recorded trips" in c.label and len(c.trips) > 0
    db.close()


# ---------- live GPS ----------
def test_driver_shares_location_and_dispatch_sees_it(world, client):
    ids, driver = world
    now = datetime.now(timezone.utc)
    ok = client.post("/api/v1/tracking/location", headers=driver, json={"latitude": 19.10, "longitude": 72.88, "accuracy_m": 12, "speed_kmh": 24})
    assert ok.status_code == 200 and ok.json() == {"stored": True, "vehicle_id": ids["van"], "reason": None}
    # Too soon after the last position, or too inaccurate: accepted but not stored.
    assert client.post("/api/v1/tracking/location", headers=driver, json={"latitude": 19.101, "longitude": 72.881}).json()["stored"] is False
    later = (now + timedelta(seconds=30)).isoformat()
    poor = client.post("/api/v1/tracking/location", headers=driver, json={"latitude": 19.2, "longitude": 72.9, "accuracy_m": 900, "recorded_at": later})
    assert poor.json()["stored"] is False and "accuracy" in poor.json()["reason"]

    dispatcher = auth_headers(client, "disp-gps@fleetopt-tests.io", "DISPATCHER")
    live = client.get("/api/v1/tracking/live", headers=dispatcher).json()
    assert len(live) == 1 and live[0]["plate_number"] == "MH-02-EE-1001" and live[0]["latitude"] == 19.10 and live[0]["age_s"] < 60


def test_gps_rules(world, client):
    ids, driver = world
    dispatcher = auth_headers(client, "disp-gps2@fleetopt-tests.io", "DISPATCHER")
    assert client.post("/api/v1/tracking/location", headers=dispatcher, json={"latitude": 19.1, "longitude": 72.8}).status_code == 403
    assert client.get("/api/v1/tracking/live", headers=driver).status_code == 403
    old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    assert client.post("/api/v1/tracking/location", headers=driver, json={"latitude": 19.1, "longitude": 72.8, "recorded_at": old}).status_code == 422
    # A stale position is not shown as live.
    db = TestingSessionLocal()
    db.add(VehicleLocation(vehicle_id=ids["van"], latitude=19.1, longitude=72.8, recorded_at=datetime.now(timezone.utc) - timedelta(minutes=30)))
    db.commit(); db.close()
    assert client.get("/api/v1/tracking/live", headers=dispatcher).json() == []
    # A driver with no vehicle has nothing to track.
    db = TestingSessionLocal()
    db.get(Driver, ids["driver"]).current_vehicle_id = None
    db.commit(); db.close()
    assert client.post("/api/v1/tracking/location", headers=driver, json={"latitude": 19.1, "longitude": 72.8}).status_code == 409


def test_executive_dashboard_uses_recorded_trips_for_finished_days(world, client):
    """The executive view covers whole days ending yesterday, so a trip recorded yesterday is what it reports."""
    ids, _ = world
    run_trip(ids)
    db = TestingSessionLocal()
    for e in db.query(TripEvent).all():
        e.at = e.at - timedelta(days=1)
    db.commit(); db.close()
    manager = auth_headers(client, "exec-rec@fleetopt-tests.io", "FLEET_MANAGER")
    body = client.get("/api/v1/analytics/executive", headers=manager).json()
    assert body["source"].startswith("Recorded trips: 1 trip and 2 stops")
    deliveries = next(k for k in body["kpis"] if k["key"] == "deliveries")
    assert deliveries["value"] == 1


def test_business_dates_follow_india_not_the_server_clock(monkeypatch):
    """Servers run on UTC: at 18:40 UTC it is already 00:10 the next day in India, and 'yesterday' must be India's."""
    import app.core.clock as clock
    from app.services.executive_analytics import resolve_period

    class Late(datetime):
        @classmethod
        def now(cls, tz=None):
            t = datetime(2026, 12, 1, 18, 40, tzinfo=timezone.utc)
            return t.astimezone(tz) if tz else t.replace(tzinfo=None)
    monkeypatch.setattr(clock, "datetime", Late)
    assert clock.operating_today().isoformat() == "2026-12-02"
    assert resolve_period(None, None).date_to.isoformat() == "2026-12-01"


def _month_of_trips(days: int, vans: int = 3, stops: int = 4):
    """`vans` vans, each finishing `stops` stops a day for `days` days before today, with GPS along each trip."""
    tz = ZoneInfo(settings.OPERATING_TIMEZONE)
    db = TestingSessionLocal()
    hub = Hub(name="Mumbai Central Depot", code="HUB-MUM-01", address="Andheri East", latitude=19.1136, longitude=72.8697,
              contact_phone="+91-22-2820-1100", operating_hours="06:00-22:00")
    db.add(hub); db.flush()
    n = 0
    for v in range(vans):
        van = Vehicle(name=f"Van {v}", plate_number=f"MH-02-BB-{2000 + v}", vehicle_type=VehicleType.VAN, max_payload_kg=1500, max_volume_m3=12,
                      fuel_efficiency_kpl=14, current_status=VehicleStatus.AVAILABLE, assigned_hub_id=hub.id)
        db.add(van); db.flush()
        drv = Driver(full_name=f"Driver {v}", license_number=f"DL-14-2021-{v:04d}", phone_number="+91-98200-11223",
                     status=DriverStatus.ON_DUTY, assigned_hub_id=hub.id, current_vehicle_id=van.id)
        db.add(drv); db.flush()
        for d in range(1, days + 1):
            start = datetime.combine(today_local() - timedelta(days=d), datetime.min.time(), tz).replace(hour=9).astimezone(timezone.utc)
            for i in range(stops):
                n += 1
                s = Shipment(tracking_number=f"SHP-M{n}", customer_name="TCS", destination_address="Powai", latitude=19.12 + i * 0.01,
                             longitude=72.88, weight_kg=100, volume_m3=1, time_window_start="08:00", time_window_end="18:00",
                             priority=ShipmentPriority.STANDARD, status=ShipmentStatus.DELIVERED, hub_id=hub.id, assigned_vehicle_id=van.id)
                db.add(s); db.flush()
                db.add_all([TripEvent(shipment_id=s.id, vehicle_id=van.id, driver_id=drv.id, kind=TripEventKind.DEPART, at=start),
                            TripEvent(shipment_id=s.id, vehicle_id=van.id, driver_id=drv.id, kind=TripEventKind.DELIVER,
                                      at=start + timedelta(minutes=30 * (i + 1)))])
            # Fixes during the trip, plus one long after it that must not count towards its distance.
            db.add_all([VehicleLocation(vehicle_id=van.id, latitude=19.1136 + 0.01 * k, longitude=72.8697, recorded_at=start + timedelta(minutes=20 * k))
                        for k in range(6)])
            db.add(VehicleLocation(vehicle_id=van.id, latitude=19.5, longitude=72.8697, recorded_at=start + timedelta(hours=8)))
    db.commit()
    db.close()


def test_recorded_trips_take_the_same_few_queries_however_many_trips(client):
    from sqlalchemy import event
    from tests.conftest import engine
    _month_of_trips(days=10)
    queries = []
    listener = lambda *args, **kwargs: queries.append(1)
    event.listen(engine, "before_cursor_execute", listener)
    try:
        db = TestingSessionLocal()
        few = recorded_trips(db, 1, today_local() - timedelta(days=1)); n_few = len(queries)
        db.close(); queries.clear()
        db = TestingSessionLocal()
        many = recorded_trips(db, 10, today_local() - timedelta(days=1)); n_many = len(queries)
        db.close()
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len(few) == 3 and len(many) == 30
    assert n_many == n_few <= 6          # events, vehicles, hubs, drivers, shipments, GPS
    # Each trip's GPS distance uses only its own fixes: 5 steps of ~1.1 km, plus the drive back, not the stray fix.
    for t in many:
        assert 5.0 < t.distance_km < 12.0, t
        assert t.driver.startswith("Driver ") and t.hub == "HUB-MUM-01" and len(t.stops) == 4


def test_executive_dashboard_loads_recorded_trips_once_per_period(client):
    from sqlalchemy import event
    from tests.conftest import engine
    _month_of_trips(days=5)
    headers = auth_headers(client, "kpi-admin@fleetopt-tests.io", "ADMIN")
    queries = []
    listener = lambda conn, cursor, statement, *args: queries.append(statement)
    event.listen(engine, "before_cursor_execute", listener)
    try:
        r = client.get("/api/v1/analytics/executive?date_from=" + (today_local() - timedelta(days=5)).isoformat()
                       + "&date_to=" + (today_local() - timedelta(days=1)).isoformat(), headers=headers)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert r.status_code == 200, r.text
    assert r.json()["source"].startswith("Recorded trips: 15 trips")
    assert sum("FROM trip_events" in q for q in queries) == 2      # the period and the one before it
    assert len(queries) <= 20
