"""
demo_data.py - The demo network and one believable working day (Track A)

Seeds the Mumbai - Navi Mumbai - Pune network the app is built around, then plays out a morning of work through the
app's own services, so every status is the result of something that happened rather than a hand-set label:

  07:50  the dispatcher approves the day's plan (dispatch plan service: assignments, routes, departure times)
  08:30  three trucks leave their depots (transit service: shipment IN_TRANSIT, truck IN_TRANSIT, driver ON_TRIP)
  09:00+ drivers arrive and deliver with a verified signature or the customer's delivery code; one delivery fails
         at the gate and waits to be redispatched
  13:30  a fourth truck is planned for the afternoon (assigned, not yet departed)

Every record written along the way (trip events, delivery proofs, audit entries, timestamps) carries the time it
happened in the story, because the app's clock is set to that moment while each step runs. Orders that still need
planning include an express dangerous-goods load (needs a hazmat-endorsed driver) and two Pune orders whose only
truck is in maintenance.

The story is "mid-morning": it happens today when seeded after 10:45 India time, otherwise on the previous day.

Idempotent: records are keyed by natural keys (email, hub code, plate, licence, tracking number) and the working day
is played only when the demo orders are first created, so seeding again changes nothing.
"""

from __future__ import annotations

import contextlib
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable, Dict, Iterator, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers every model)
import app.models.base as model_base
import app.services.transit_fsm as transit_module
from app.core.config import settings
from app.core.database import SessionLocal, engine as default_engine
from app.core.migrations import reset_database, upgrade_database
from app.core.logging import logger
from app.core.security import hash_password
from app.models.audit import AuditAction, AuditLog
from app.models.fleet import Driver, DriverStatus, Hub, LicenseType, Vehicle, VehicleStatus, VehicleType
from app.models.shipment import Shipment, ShipmentPriority, ShipmentStatus
from app.models.user import User, UserRole
from app.schemas.shipment import PlanChange, PlanDriver, PlanShipment
from app.schemas.transit import TransitFailureReason
from app.services import delivery_proof
from app.services.audit_service import record_audit_event
from app.services.dispatch_plan import apply_plan
from app.services.transit_fsm import TransitFSMService

DEMO_PASSWORD = "password123"   # demo databases only
STORY_TIME = time(10, 45)        # the working day is shown as it stands at this time (India)

USERS = [
    ("admin@fleetopt.io", "Chief Dispatch Officer (Admin)", UserRole.ADMIN),
    ("manager@fleetopt.io", "Regional Fleet Manager", UserRole.FLEET_MANAGER),
    ("dispatcher@fleetopt.io", "Primary Dispatch Operator", UserRole.DISPATCHER),
    ("driver@fleetopt.io", "Rajesh Kumar", UserRole.DRIVER),
    ("vikramjit@fleetopt.io", "Vikramjit Singh", UserRole.DRIVER),
    ("priya@fleetopt.io", "Priya Mehta", UserRole.DRIVER),
    ("neha@fleetopt.io", "Neha Kulkarni", UserRole.DRIVER),
]

# These accounts share one published password (the frontend signs in with them in demo mode), so anything they can
# read is effectively public. Endpoints holding personal data refuse them (see api/v1/demo_requests.py).
PUBLISHED_DEMO_EMAILS = frozenset(email for email, _, _ in USERS)

HUBS = [
    dict(code="HUB-MUM-01", name="Mumbai Central Depot", address="Plot 45, MIDC, Andheri East, Mumbai", latitude=19.1136, longitude=72.8697,
         contact_phone="+91-22-2820-1100", operating_hours="06:00-22:00"),
    dict(code="HUB-NV-02", name="Navi Mumbai Distribution Center", address="Sector 19, Vashi, Navi Mumbai", latitude=19.0760, longitude=72.9986,
         contact_phone="+91-22-2780-4400", operating_hours="05:00-23:00"),
    dict(code="HUB-PNQ-03", name="Pune Regional Gateway", address="Phase 2, Hinjawadi, Pune", latitude=18.5913, longitude=73.7389,
         contact_phone="+91-20-6710-2200", operating_hours="06:00-22:00"),
]

# (hub code, fields). Statuses before the day starts; the day's events move trucks to IN_TRANSIT.
VEHICLES = [
    ("HUB-MUM-01", dict(name="Alpha Prime Van", plate_number="MH-02-EE-1001", vehicle_type=VehicleType.VAN, max_payload_kg=1500, max_volume_m3=12,
                        fuel_efficiency_kpl=14.2, current_status=VehicleStatus.AVAILABLE)),
    ("HUB-MUM-01", dict(name="Heavy Box Carrier", plate_number="MH-04-AB-2045", vehicle_type=VehicleType.BOX_TRUCK, max_payload_kg=3500, max_volume_m3=24.5,
                        fuel_efficiency_kpl=8.5, current_status=VehicleStatus.AVAILABLE)),
    ("HUB-NV-02", dict(name="Eco Cargo Electric", plate_number="MH-01-EV-8822", vehicle_type=VehicleType.EV, max_payload_kg=950, max_volume_m3=8,
                       fuel_efficiency_kpl=18, current_status=VehicleStatus.AVAILABLE)),
    ("HUB-PNQ-03", dict(name="Interstate Hauler", plate_number="MH-12-QQ-4001", vehicle_type=VehicleType.SEMI_TRUCK, max_payload_kg=8500, max_volume_m3=55,
                        fuel_efficiency_kpl=5.8, current_status=VehicleStatus.MAINTENANCE)),
    ("HUB-NV-02", dict(name="Metro Box Truck", plate_number="MH-43-BX-3310", vehicle_type=VehicleType.BOX_TRUCK, max_payload_kg=2500, max_volume_m3=18,
                       fuel_efficiency_kpl=9.2, current_status=VehicleStatus.AVAILABLE)),
    ("HUB-NV-02", dict(name="City Runner Van", plate_number="MH-43-CV-7712", vehicle_type=VehicleType.VAN, max_payload_kg=1200, max_volume_m3=10,
                       fuel_efficiency_kpl=13.5, current_status=VehicleStatus.AVAILABLE)),
]

# (hub code, usual vehicle plate, login email, fields). Amit, Suresh and Imran have no app login on purpose, so the
# "no app login" flow can be shown (Imran is still planned: his route has to be shared another way).
DRIVERS = [
    ("HUB-MUM-01", "MH-02-EE-1001", "driver@fleetopt.io", dict(full_name="Rajesh Kumar", license_number="DL-14-2021-9988", license_type=LicenseType.COMMERCIAL,
                                                               phone_number="+91-98200-11223", status=DriverStatus.ON_DUTY, max_driving_hours_per_day=8, hazmat_endorsed=True)),
    ("HUB-MUM-01", "MH-04-AB-2045", "vikramjit@fleetopt.io", dict(full_name="Vikramjit Singh", license_number="MH04-2015-88319", license_type=LicenseType.CLASS_A,
                                                                  phone_number="+91-98700-44556", status=DriverStatus.ON_DUTY, max_driving_hours_per_day=10)),
    ("HUB-NV-02", None, None, dict(full_name="Amit Patil", license_number="MH01-2020-55441", license_type=LicenseType.CLASS_B,
                                   phone_number="+91-99600-77889", status=DriverStatus.RESTING, max_driving_hours_per_day=8)),
    ("HUB-PNQ-03", None, None, dict(full_name="Suresh Reddy", license_number="KA01-2019-33441", license_type=LicenseType.COMMERCIAL,
                                    phone_number="+91-98450-99887", status=DriverStatus.OFF_DUTY, max_driving_hours_per_day=9, hazmat_endorsed=True)),
    ("HUB-NV-02", "MH-01-EV-8822", "priya@fleetopt.io", dict(full_name="Priya Mehta", license_number="GJ01-2022-12345", license_type=LicenseType.CLASS_B,
                                                             phone_number="+91-97200-55678", status=DriverStatus.ON_DUTY, max_driving_hours_per_day=8)),
    ("HUB-NV-02", None, "neha@fleetopt.io", dict(full_name="Neha Kulkarni", license_number="MH43-2018-77120", license_type=LicenseType.COMMERCIAL,
                                                 phone_number="+91-98190-33445", status=DriverStatus.ON_DUTY, max_driving_hours_per_day=9, hazmat_endorsed=True)),
    ("HUB-NV-02", None, None, dict(full_name="Imran Shaikh", license_number="MH43-2019-55018", license_type=LicenseType.COMMERCIAL,
                                   phone_number="+91-98330-22114", status=DriverStatus.ON_DUTY, max_driving_hours_per_day=9)),
]

P = ShipmentPriority
# (hub code, fields). Real addresses; every order starts unplanned and the day's plan assigns it.
SHIPMENTS = [
    ("HUB-MUM-01", dict(tracking_number="SHP-001-MUM", customer_name="Reliance Industries", destination_address="Plot C-22, G Block, BKC, Bandra East, Mumbai 400051",
                        latitude=19.066, longitude=72.865, weight_kg=450, volume_m3=3.2, time_window_start="09:00", time_window_end="12:00", priority=P.HIGH)),
    ("HUB-MUM-01", dict(tracking_number="SHP-002-MUM", customer_name="TCS Logistics", destination_address="Hiranandani Business Park, Powai, Mumbai 400076",
                        latitude=19.1176, longitude=72.906, weight_kg=180, volume_m3=1.5, time_window_start="10:00", time_window_end="14:00", priority=P.STANDARD)),
    ("HUB-NV-02", dict(tracking_number="SHP-003-NV", customer_name="Flipkart Supply Chain", destination_address="Sector 11, CBD Belapur, Navi Mumbai 400614",
                       latitude=19.0235, longitude=73.04, weight_kg=920, volume_m3=7.8, time_window_start="12:00", time_window_end="16:00", priority=P.EXPRESS,
                       hazard_class="3")),   # paints and thinners: flammable liquid, needs a hazmat-endorsed driver (SOP-HZ-001)
    ("HUB-PNQ-03", dict(tracking_number="SHP-004-PNQ", customer_name="Amazon India", destination_address="Paud Road, Kothrud, Pune 411038",
                        latitude=18.5074, longitude=73.8077, weight_kg=640, volume_m3=5.1, time_window_start="14:00", time_window_end="18:00", priority=P.STANDARD)),
    ("HUB-MUM-01", dict(tracking_number="SHP-005-MUM", customer_name="HDFC Bank", destination_address="Ramon House, Nariman Point, Mumbai 400021",
                        latitude=18.9256, longitude=72.8242, weight_kg=120, volume_m3=0.8, time_window_start="09:30", time_window_end="11:00", priority=P.EXPRESS)),
    ("HUB-NV-02", dict(tracking_number="SHP-006-NV", customer_name="Reliance Retail", destination_address="Sector 15, Nerul, Navi Mumbai 400706",
                       latitude=19.033, longitude=73.0297, weight_kg=260, volume_m3=1.9, time_window_start="09:00", time_window_end="12:00", priority=P.STANDARD)),
    ("HUB-NV-02", dict(tracking_number="SHP-007-NV", customer_name="DMart Logistics", destination_address="Sector 7, Kharghar, Navi Mumbai 410210",
                       latitude=19.0473, longitude=73.0699, weight_kg=310, volume_m3=2.4, time_window_start="09:30", time_window_end="10:15", priority=P.HIGH)),
    ("HUB-NV-02", dict(tracking_number="SHP-008-NV", customer_name="Godrej Appliances", destination_address="TTC Industrial Area, Airoli, Navi Mumbai 400708",
                       latitude=19.159, longitude=72.9986, weight_kg=180, volume_m3=1.2, time_window_start="11:00", time_window_end="15:00", priority=P.STANDARD)),
    ("HUB-MUM-01", dict(tracking_number="SHP-009-MUM", customer_name="Myntra Fulfilment", destination_address="Linking Road, Bandra West, Mumbai 400050",
                        latitude=19.0596, longitude=72.8295, weight_kg=140, volume_m3=1.1, time_window_start="09:00", time_window_end="12:30", priority=P.HIGH)),
    ("HUB-MUM-01", dict(tracking_number="SHP-010-MUM", customer_name="Tata CLiQ", destination_address="Kamala Mills, Lower Parel, Mumbai 400013",
                        latitude=18.998, longitude=72.83, weight_kg=220, volume_m3=1.6, time_window_start="10:00", time_window_end="13:00", priority=P.STANDARD)),
    ("HUB-MUM-01", dict(tracking_number="SHP-011-MUM", customer_name="Nykaa Warehouse", destination_address="LBS Marg, Ghatkopar West, Mumbai 400086",
                        latitude=19.086, longitude=72.9081, weight_kg=160, volume_m3=1.0, time_window_start="11:30", time_window_end="16:00", priority=P.LOW)),
    ("HUB-NV-02", dict(tracking_number="SHP-012-NV", customer_name="Haldiram's Foods", destination_address="Plot D-24, TTC Industrial Area, Turbhe MIDC, Navi Mumbai 400705",
                       latitude=19.0625, longitude=73.0228, weight_kg=600, volume_m3=4.5, time_window_start="14:00", time_window_end="17:00", priority=P.STANDARD)),
    ("HUB-NV-02", dict(tracking_number="SHP-013-NV", customer_name="Seawoods Grand Central Retail", destination_address="Seawoods Grand Central, Sector 40, Seawoods, Navi Mumbai 400706",
                       latitude=19.0212, longitude=73.018, weight_kg=350, volume_m3=2.8, time_window_start="14:30", time_window_end="18:00", priority=P.HIGH)),
    ("HUB-PNQ-03", dict(tracking_number="SHP-014-PNQ", customer_name="Bajaj Electricals", destination_address="Dange Chowk, Wakad, Pune 411057",
                        latitude=18.6022, longitude=73.7644, weight_kg=480, volume_m3=3.6, time_window_start="13:00", time_window_end="17:00", priority=P.HIGH)),
]

# The day's plan: (truck, departure, stops in visiting order). Orders sit on the truck in the order that fits their
# delivery windows (e.g. Bandra opens at 09:00 and Powai at 10:00, so the van goes west first).
PLAN = [
    ("MH-02-EE-1001", "Rajesh Kumar", "08:30", ["SHP-009-MUM", "SHP-002-MUM", "SHP-011-MUM"]),
    ("MH-04-AB-2045", "Vikramjit Singh", "08:40", ["SHP-001-MUM", "SHP-005-MUM", "SHP-010-MUM"]),
    ("MH-01-EV-8822", "Priya Mehta", "08:45", ["SHP-006-NV", "SHP-007-NV", "SHP-008-NV"]),
    ("MH-43-BX-3310", "Imran Shaikh", "13:30", ["SHP-012-NV", "SHP-013-NV"]),     # afternoon run, not yet departed
]
PLAN_APPROVED_AT = "07:50"

# What happened by mid-morning, in order. ("depart", truck) | ("arrive", order) | ("signature"/"code", order, recipient)
# | ("fail", order, reason, note). Every arrival is after its window opens and before it closes.
EVENTS: List[Tuple] = [
    ("08:30", "depart", "MH-02-EE-1001"),
    ("08:40", "depart", "MH-04-AB-2045"),
    ("08:45", "depart", "MH-01-EV-8822"),
    ("09:02", "arrive", "SHP-009-MUM"),
    ("09:04", "arrive", "SHP-006-NV"),
    ("09:05", "arrive", "SHP-001-MUM"),
    ("09:08", "signature", "SHP-009-MUM", "Store manager (A. Shaikh)"),
    ("09:10", "code", "SHP-006-NV", "Store front desk (K. Patil)"),
    ("09:15", "signature", "SHP-001-MUM", "Goods inward (R. Iyer)"),
    ("09:38", "arrive", "SHP-007-NV"),
    ("09:44", "signature", "SHP-007-NV", "Warehouse lead (S. More)"),
    ("10:02", "arrive", "SHP-005-MUM"),
    ("10:05", "arrive", "SHP-002-MUM"),
    ("10:10", "fail", "SHP-005-MUM", TransitFailureReason.ACCESS_RESTRICTED,
     "Building security would not allow entry without a gate pass; the branch asked to rebook for the afternoon."),
    ("10:12", "code", "SHP-002-MUM", "Reception (P. Nair)"),
]

# A signature drawn on the phone: strokes of (x, y) points between 0 and 1.
SIGNATURE = [[[0.08 + i * 0.021, 0.52 + (0.09 if i % 2 else -0.09)] for i in range(38)],
             [[0.18 + i * 0.03, 0.70] for i in range(14)]]


# ── Story clock ───────────────────────────────────────────────────────────────
@contextlib.contextmanager
def _clock(at: datetime) -> Iterator[None]:
    """While active, the app's 'now' (record timestamps, transit responses) is `at`."""
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz) if tz else at.astimezone(timezone.utc).replace(tzinfo=None)

    modules = (model_base, transit_module)
    saved = [(m, m.datetime) for m in modules]
    for m in modules:
        m.datetime = _Frozen
    try:
        yield
    finally:
        for m, original in saved:
            m.datetime = original


def story_day(now: Optional[datetime] = None) -> date:
    """Today (India) when it is already past mid-morning, otherwise yesterday, so no event is in the future."""
    local = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(settings.OPERATING_TIMEZONE))
    return local.date() if local.time() >= STORY_TIME else local.date() - timedelta(days=1)


def _at(day: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day, time(h, m), ZoneInfo(settings.OPERATING_TIMEZONE)).astimezone(timezone.utc)


# ── Seeding ──────────────────────────────────────────────────────────────────
def seed(reset: bool = False, session_factory: Callable[[], Session] = SessionLocal, bind: Engine = default_engine,
         now: Optional[datetime] = None) -> bool:
    """Adds whatever is missing. Returns True when the working day was played (first run)."""
    if reset:
        logger.info("Resetting the demo database (dropping every table)...")
        reset_database(bind)
    else:
        upgrade_database(bind)
    db = session_factory()
    try:
        day = story_day(now)
        with _clock(_at(day, "07:30")):
            users = _ensure_users(db)
            hubs = {h["code"]: _get_or_add(db, Hub, Hub.code == h["code"], lambda h=h: Hub(**h)) for h in HUBS}
            vehicles = {v["plate_number"]: _get_or_add(db, Vehicle, Vehicle.plate_number == v["plate_number"],
                                                       lambda c=code, v=v: Vehicle(assigned_hub_id=hubs[c].id, **v)) for code, v in VEHICLES}
            drivers = _ensure_drivers(db, hubs, vehicles, users)
            existing = {t for (t,) in db.query(Shipment.tracking_number).filter(
                Shipment.tracking_number.in_([s["tracking_number"] for _, s in SHIPMENTS])).all()}
            fresh_day = not existing
            shipments = {s["tracking_number"]: _get_or_add(db, Shipment, Shipment.tracking_number == s["tracking_number"],
                                                           lambda c=code, s=s: Shipment(hub_id=hubs[c].id, status=ShipmentStatus.UNASSIGNED, **s))
                         for code, s in SHIPMENTS}
            if not db.query(AuditLog).first():
                admin = users["admin@fleetopt.io"]
                record_audit_event(db, admin, AuditAction.ASSET_CREATED, "Hub", hubs["HUB-MUM-01"].id,
                                   f"Demo network set up: {len(HUBS)} hubs, {len(VEHICLES)} vehicles, {len(DRIVERS)} drivers, {len(SHIPMENTS)} orders")
            db.commit()
        if fresh_day:
            _play_day(db, day, users, vehicles, drivers, shipments)
            logger.info(f"Demo working day played for {day.isoformat()}.")
        return fresh_day
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _get_or_add(db: Session, model, where, make):
    row = db.query(model).filter(where).first()
    if row is None:
        row = make()
        db.add(row)
        db.flush()
    return row


def _ensure_users(db: Session) -> Dict[str, User]:
    out = {}
    for email, name, role in USERS:
        out[email] = _get_or_add(db, User, User.email == email,
                                 lambda e=email, n=name, r=role: User(email=e, hashed_password=hash_password(DEMO_PASSWORD), full_name=n, role=r, is_active=True))
    return out


def _ensure_drivers(db: Session, hubs, vehicles, users) -> Dict[str, Driver]:
    out = {}
    for code, plate, email, d in DRIVERS:
        drv = _get_or_add(db, Driver, Driver.license_number == d["license_number"],
                          lambda c=code, p=plate, d=d: Driver(assigned_hub_id=hubs[c].id, current_vehicle_id=vehicles[p].id if p else None, **d))
        if email and drv.user_id is None and not db.query(Driver).filter(Driver.user_id == users[email].id).first():
            drv.user_id = users[email].id     # one profile per account
        out[drv.full_name] = drv
    return out


def _play_day(db: Session, day: date, users, vehicles, drivers, shipments) -> None:
    dispatcher = users["dispatcher@fleetopt.io"]

    # 07:50 the dispatcher approves the plan: orders onto trucks in visiting order, drivers onto their trucks.
    with _clock(_at(day, PLAN_APPROVED_AT)):
        plan_shipments, plan_drivers = [], []
        for plate, driver_name, depart, stops in PLAN:
            v, d = vehicles[plate], drivers[driver_name]
            for seq, tn in enumerate(stops):
                s = shipments[tn]
                plan_shipments.append(PlanShipment(id=s.id, expected_status=s.status, expected_vehicle_id=s.assigned_vehicle_id,
                                                   expected_route_sequence=s.route_sequence, expected_dispatch_time=s.dispatch_time,
                                                   status=ShipmentStatus.ASSIGNED, assigned_vehicle_id=v.id, route_sequence=seq, dispatch_time=depart))
            plan_drivers.append(PlanDriver(id=d.id, expected_status=d.status, expected_vehicle_id=d.current_vehicle_id,
                                           status=DriverStatus.ON_DUTY, current_vehicle_id=v.id))
        apply_plan(db, PlanChange(reason="Morning dispatch plan approved", shipments=plan_shipments, drivers=plan_drivers), dispatcher)

    # The customers who confirm with a code got it from dispatch when the plan was approved.
    codes: Dict[str, str] = {}
    with _clock(_at(day, PLAN_APPROVED_AT)):
        for _, kind, key, *_ in EVENTS:
            if kind == "code":
                codes[key] = delivery_proof.issue_code(db, shipments[key], dispatcher)

    actor_for = {plate: db.get(User, drivers[name].user_id) if drivers[name].user_id else dispatcher for plate, name, _, _ in PLAN}
    truck_of = {tn: plate for plate, _, _, stops in PLAN for tn in stops}
    for hhmm, kind, key, *rest in EVENTS:
        with _clock(_at(day, hhmm)):
            if kind == "depart":
                for tn in next(stops for plate, _, _, stops in PLAN if plate == key):
                    TransitFSMService.depart_shipment(db, shipments[tn].id, actor_for[key])
                continue
            s, actor = shipments[key], actor_for[truck_of[key]]
            if kind == "arrive":
                TransitFSMService.arrive_at_stop(db, s.id, actor, latitude=s.latitude, longitude=s.longitude)
            elif kind == "signature":
                TransitFSMService.deliver_shipment(db, s.id, rest[0], actor, signature=SIGNATURE)
            elif kind == "code":
                TransitFSMService.deliver_shipment(db, s.id, rest[0], actor, delivery_code=codes[key])
            elif kind == "fail":
                TransitFSMService.fail_delivery(db, s.id, rest[0], rest[1], actor)


# ── Start-up hook ────────────────────────────────────────────────────────────
_LOCK_KEY = 7260415    # PostgreSQL advisory lock: one server process seeds, the others wait and find it done


def seed_from_settings(bind: Engine = default_engine) -> None:
    """SEED_DEMO_DATA=true adds the demo network and day when missing; =reset wipes the database first (demo only)."""
    mode = (settings.SEED_DEMO_DATA or "false").strip().lower()
    if mode not in {"true", "1", "yes", "reset"}:
        return
    with bind.connect() as conn:
        pg = conn.dialect.name == "postgresql"
        if pg:
            conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _LOCK_KEY})
        try:
            played = seed(reset=mode == "reset", bind=bind)
            logger.info("Demo data ready" + (" (working day played)." if played else " (already present)."))
        finally:
            if pg:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
