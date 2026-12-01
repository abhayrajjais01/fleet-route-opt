"""
recorded_history.py - Real trips from what drivers actually did (Track A)

Builds the same TripRecord objects the metrics engine uses, but from recorded trip events (services/trip_log.py)
instead of the simulation:

  trip      = one vehicle on one local day that departed (a DEPART event) and finished at least one stop
  arrival   = the ARRIVE event's time at the stop (or the DELIVER / FAIL time when the driver skipped "arrived")
  delivered = a DELIVER event exists (it required a verified code or signature); FAIL counts as not delivered
  distance  = the GPS track from departure to the last stop (consecutive fixes, implausible jumps ignored) plus the
              drive back to the hub; without at least two GPS fixes, the planned road estimate in the visited order
  duration  = departure to the last stop's outcome, plus the drive back to the hub

choose_history() picks the data a report runs on: "recorded" trips, the "simulated" history, or "auto" (recorded
trips when the period has any, otherwise the simulation), and says which one it used.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.clock import operating_today
from app.core.config import settings
from app.models.fleet import Driver, Hub, Vehicle
from app.models.shipment import Shipment
from app.models.tracking import TripEvent, TripEventKind, VehicleLocation
from app.services.analytics.metrics import StopRecord, TripRecord
from app.services.optimizer.distance_matrix import haversine_km, road_distance_km, travel_minutes

MAX_GPS_SPEED_KMH = 120.0     # a jump implying more than this between fixes is a GPS glitch, not driving


def _tz() -> ZoneInfo:
    return ZoneInfo(settings.OPERATING_TIMEZONE)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _local(t: datetime) -> datetime:
    return _aware(t).astimezone(_tz())


def _minutes(t: datetime) -> float:
    lt = _local(t)
    return lt.hour * 60 + lt.minute + lt.second / 60


def _hhmm_to_min(s: str) -> int:
    h, _, m = (s or "17:00").partition(":")
    return int(h) * 60 + int(m or 0)


def gps_km(fixes: Sequence[Tuple[datetime, float, float]]) -> float:
    """Distance along consecutive GPS fixes, skipping jumps faster than a truck can drive."""
    km = 0.0
    for (t0, la0, lo0), (t1, la1, lo1) in zip(fixes, fixes[1:]):
        step = haversine_km(la0, lo0, la1, lo1)
        hours = max((_aware(t1) - _aware(t0)).total_seconds() / 3600, 1e-6)
        if step / hours <= MAX_GPS_SPEED_KMH:
            km += step
    return km


def recorded_trips(db: Session, days: int, end: date) -> List[TripRecord]:
    tz = _tz()
    start_utc = datetime.combine(end - timedelta(days=days - 1), time.min, tz).astimezone(timezone.utc)
    end_utc = datetime.combine(end + timedelta(days=1), time.min, tz).astimezone(timezone.utc)
    events = (db.query(TripEvent).filter(TripEvent.at >= start_utc, TripEvent.at < end_utc, TripEvent.vehicle_id.isnot(None))
              .order_by(TripEvent.at).all())
    groups: Dict[Tuple[date, int], List[TripEvent]] = defaultdict(list)
    for e in events:
        groups[(_local(e.at).date(), e.vehicle_id)].append(e)

    trips: List[TripRecord] = []
    for (day, vehicle_id), evs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        departs = [e for e in evs if e.kind == TripEventKind.DEPART]
        outcomes: Dict[int, TripEvent] = {}
        arrivals: Dict[int, TripEvent] = {}
        for e in evs:
            if e.kind in (TripEventKind.DELIVER, TripEventKind.FAIL):
                outcomes[e.shipment_id] = e          # the last outcome wins
            elif e.kind == TripEventKind.ARRIVE:
                arrivals.setdefault(e.shipment_id, e)
        if not departs or not outcomes:
            continue                                  # not started, or nothing finished yet: not a reportable trip
        vehicle = db.get(Vehicle, vehicle_id)
        if vehicle is None:
            continue
        hub: Optional[Hub] = db.get(Hub, vehicle.assigned_hub_id)
        driver_id = next((e.driver_id for e in evs if e.driver_id), None)
        driver = db.get(Driver, driver_id) if driver_id else None
        shipments = {s.id: s for s in db.query(Shipment).filter(Shipment.id.in_(list(outcomes))).all()}

        departed = min(e.at for e in departs)
        visits = sorted(outcomes.values(), key=lambda e: arrivals.get(e.shipment_id, e).at)
        stops: List[StopRecord] = []
        for out in visits:
            s = shipments.get(out.shipment_id)
            if s is None:
                continue
            arrived = arrivals.get(out.shipment_id, out).at
            stops.append(StopRecord(
                shipment_id=s.tracking_number, customer=s.customer_name, window_close=_hhmm_to_min(s.time_window_end),
                arrival=_minutes(arrived), delivered=out.kind == TripEventKind.DELIVER, in_full=out.kind == TripEventKind.DELIVER,
                weight_kg=s.weight_kg, priority=s.priority.value, latitude=s.latitude, longitude=s.longitude))
        if not stops or hub is None:
            continue

        hub_pt = (hub.latitude, hub.longitude)
        pts = [(shipments[e.shipment_id].latitude, shipments[e.shipment_id].longitude) for e in visits if e.shipment_id in shipments]
        last = pts[-1]
        back_km, back_min = road_distance_km(*last, *hub_pt), travel_minutes(*last, *hub_pt, vehicle.vehicle_type.value)
        finished = max(e.at for e in visits)
        fixes = [(f.recorded_at, f.latitude, f.longitude) for f in
                 db.query(VehicleLocation).filter(VehicleLocation.vehicle_id == vehicle_id, VehicleLocation.recorded_at >= departed,
                                                  VehicleLocation.recorded_at <= finished).order_by(VehicleLocation.recorded_at).all()]
        if len(fixes) >= 2:
            out_km = gps_km(fixes)
        else:
            path = [hub_pt, *pts]
            out_km = sum(road_distance_km(*a, *b) for a, b in zip(path, path[1:]))
        trips.append(TripRecord(
            trip_id=f"{day.isoformat()}-{vehicle.plate_number}", date=day.isoformat(), hub=hub.code, vehicle_id=vehicle.plate_number,
            vehicle_type=vehicle.vehicle_type.value, driver=driver.full_name if driver else "Unassigned",
            distance_km=round(out_km + back_km, 2), separate_trips_km=round(sum(2 * road_distance_km(*hub_pt, *p) for p in pts), 2),
            duration_min=round((_aware(finished) - _aware(departed)).total_seconds() / 60 + back_min, 1),
            load_kg=sum(s.weight_kg for s in stops), payload_kg=vehicle.max_payload_kg, fuel_kpl=vehicle.fuel_efficiency_kpl, stops=stops))
    return trips


@dataclass(frozen=True)
class HistoryChoice:
    trips: Tuple[TripRecord, ...]
    kind: str            # "recorded" or "simulated"
    label: str


def choose_history(db: Optional[Session], days: int, end: Optional[date] = None, source: str = "auto") -> HistoryChoice:
    """
    The trips a report runs on, and which kind they are. `source`: auto | recorded | simulated.
    With an explicit `end`, both kinds cover the `days` days ending on it. Without one, recorded trips end today (so this
    morning's deliveries count) and the simulation ends yesterday.
    """
    from app.services.analytics.history import history, simulated_history
    today = operating_today()
    recorded: List[TripRecord] = recorded_trips(db, days, end or today) if db is not None and source in ("auto", "recorded") else []
    if source == "recorded" or (source == "auto" and recorded):
        n_stops = sum(len(t.stops) for t in recorded)
        trips_txt = f"{len(recorded)} trip" + ("" if len(recorded) == 1 else "s")
        stops_txt = f"{n_stops} stop" + ("" if n_stops == 1 else "s")
        return HistoryChoice(tuple(recorded), "recorded",
                             f"Recorded trips: {trips_txt} and {stops_txt} completed in the driver app")
    sim = simulated_history(days, end) if end else history(days)
    return HistoryChoice(sim, "simulated",
                         f"Simulated dispatch history: {days} days replayed through the VRPTW solver and ETA engine (no recorded trips in this period)"
                         if source == "auto" else f"Simulated dispatch history: {days} days replayed through the VRPTW solver and ETA engine")
