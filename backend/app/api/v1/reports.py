"""
reports.py - Operational Metrics & Export API (US-007, Weeks 13-14 · Track A: Manthan Nimodiya)

Endpoints (all accept the same filters, so the dashboard, CSV and PDF always agree):
- GET /reports/metrics      KPIs + per-hub / per-vehicle-type / per-driver breakdowns + daily series
- GET /reports/export.csv   one row per delivery attempt, for operational audits
- GET /reports/summary.pdf  printable executive trip summary

Data source: simulated dispatch history (see services/analytics/history.py) until completed trips are persisted.
"""

from datetime import date
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.clock import operating_today
from app.core.security import require_roles
from app.models.user import UserRole
from pydantic import BaseModel

from app.services.analytics.exports import stops_csv, stops_xlsx, summary_pdf
from app.services.analytics.history import history
from app.services.analytics.recorded_history import HistoryChoice, choose_history
from app.core.database import get_db
from sqlalchemy.orm import Session
from app.services.analytics.metrics import (
    DEFAULT_DRIVER_COST_PER_HOUR,
    DEFAULT_FUEL_PRICE_PER_L,
    TripRecord,
    breakdown,
    compute_metrics,
    filter_trips,
)

# Operational KPIs and customer-level exports are business data: managers and dispatchers only (not drivers).
router = APIRouter(dependencies=[Depends(require_roles([UserRole.ADMIN, UserRole.FLEET_MANAGER, UserRole.DISPATCHER]))])

DEFINITIONS = {
    "otif_pct": "Stops delivered inside the window and in full, as a share of all stops",
    "on_time_pct": "Stops whose actual arrival was before the window closed",
    "sla_breach_pct": "Stops that arrived after the window closed",
    "avg_transit_min": "Mean trip duration from hub departure to hub return",
    "route_efficiency_index": "Separate-trip km divided by actual km (higher means more consolidation)",
    "fuel_l_per_100km": "Litres of fuel per 100 km driven",
    "cost_per_ton_km": "(Fuel + driver cost) per tonne-km moved; tonne-km assumes a linear unload over the route",
    "fleet_utilisation_pct": "Trip load as a share of vehicle payload",
    "overtime_cost": "Extra pay for hours beyond an 8-hour shift (overtime at twice the ordinary rate, MTW Act 1961 s.27)",
    "co2_kg": "Diesel 2.68 kg CO2 per litre; EVs 0.17 kWh/km on India's grid at 0.716 kg CO2 per kWh",
    "saving_vs_separate": "Cost saved by combining deliveries, versus a separate round trip to each customer",
}


class Filters(BaseModel):
    days: int
    hub: Optional[str]
    vehicle_type: Optional[str]
    driver: Optional[str]


class MetricsResponse(BaseModel):
    source: str
    source_kind: str = "simulated"   # "recorded" (driver-app trips) or "simulated"
    filters: Filters
    assumptions: Dict[str, float]
    definitions: Dict[str, str]
    kpis: Dict[str, float]
    by_hub: Dict[str, Dict[str, float]]
    by_vehicle_type: Dict[str, Dict[str, float]]
    by_driver: Dict[str, Dict[str, float]]
    daily: List[Dict[str, float | str]]
    options: Dict[str, List[str]]


def _choice(db: Session, days: int, source: str) -> HistoryChoice:
    return choose_history(db, days, source=source)


def _trips(db: Session, days: int, hub: Optional[str], vehicle_type: Optional[str], driver: Optional[str], source: str = "auto") -> List[TripRecord]:
    return filter_trips(_choice(db, days, source).trips, hub=hub, vehicle_type=vehicle_type, driver=driver)


def _filters_text(hub, vehicle_type, driver) -> str:
    parts = [p for p in [hub, vehicle_type, driver] if p]
    return ", ".join(parts) if parts else "all hubs, vehicles and drivers"


DaysQ = Query(30, ge=1, le=90, description="Number of past days")
HubQ = Query(None, description="Hub code, e.g. HUB-MUM-01")
TypeQ = Query(None, description="VAN, EV, BOX_TRUCK or SEMI_TRUCK")
DriverQ = Query(None, description="Driver full name")
FuelQ = Query(DEFAULT_FUEL_PRICE_PER_L, gt=0, description="Fuel price per litre (₹)")
WageQ = Query(DEFAULT_DRIVER_COST_PER_HOUR, gt=0, description="Driver cost per hour (₹)")
SourceQ = Query("auto", pattern="^(auto|recorded|simulated)$",
                description="recorded: trips completed in the driver app; simulated: replayed history; auto: recorded when there are any")


@router.get("/metrics", response_model=MetricsResponse, summary="Operational KPIs with breakdowns")
def metrics(days: int = DaysQ, hub: Optional[str] = HubQ, vehicle_type: Optional[str] = TypeQ, driver: Optional[str] = DriverQ,
            fuel_price: float = FuelQ, driver_cost: float = WageQ, source: str = SourceQ, db: Session = Depends(get_db)):
    choice = _choice(db, days, source)
    trips = filter_trips(choice.trips, hub=hub, vehicle_type=vehicle_type, driver=driver)
    kw = dict(fuel_price_per_l=fuel_price, driver_cost_per_hour=driver_cost)
    everything = choice.trips
    daily = [{"date": d, **m.as_dict()} for d, m in breakdown(trips, lambda t: t.date, **kw).items()]
    return MetricsResponse(
        source=choice.label,
        source_kind=choice.kind,
        filters=Filters(days=days, hub=hub, vehicle_type=vehicle_type, driver=driver),
        assumptions={"fuel_price_per_l": fuel_price, "driver_cost_per_hour": driver_cost},
        definitions=DEFINITIONS,
        kpis=compute_metrics(trips, **kw).as_dict(),
        by_hub={k: v.as_dict() for k, v in breakdown(trips, lambda t: t.hub, **kw).items()},
        by_vehicle_type={k: v.as_dict() for k, v in breakdown(trips, lambda t: t.vehicle_type, **kw).items()},
        by_driver={k: v.as_dict() for k, v in breakdown(trips, lambda t: t.driver, **kw).items()},
        daily=daily,
        options={"hubs": sorted({t.hub for t in everything}), "vehicle_types": sorted({t.vehicle_type for t in everything}),
                 "drivers": sorted({t.driver for t in everything})},
    )


@router.get("/export.csv", summary="CSV export of every delivery attempt", response_class=Response)
def export_csv(days: int = DaysQ, hub: Optional[str] = HubQ, vehicle_type: Optional[str] = TypeQ, driver: Optional[str] = DriverQ,
               source: str = SourceQ, db: Session = Depends(get_db)):
    body = stops_csv(_trips(db, days, hub, vehicle_type, driver, source))
    name = f"fleet-deliveries-{operating_today().isoformat()}.csv"
    return Response(body, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/export.xlsx", summary="Excel export: deliveries, KPIs and per-hub sheets", response_class=Response)
def export_xlsx(days: int = DaysQ, hub: Optional[str] = HubQ, vehicle_type: Optional[str] = TypeQ, driver: Optional[str] = DriverQ,
                fuel_price: float = FuelQ, driver_cost: float = WageQ, source: str = SourceQ, db: Session = Depends(get_db)):
    body = stops_xlsx(_trips(db, days, hub, vehicle_type, driver, source), fuel_price, driver_cost)
    name = f"fleet-deliveries-{operating_today().isoformat()}.xlsx"
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/summary.pdf", summary="Printable executive trip summary", response_class=Response)
def export_pdf(days: int = DaysQ, hub: Optional[str] = HubQ, vehicle_type: Optional[str] = TypeQ, driver: Optional[str] = DriverQ,
               fuel_price: float = FuelQ, driver_cost: float = WageQ, source: str = SourceQ, db: Session = Depends(get_db)):
    pdf = summary_pdf(_trips(db, days, hub, vehicle_type, driver, source), _filters_text(hub, vehicle_type, driver), fuel_price, driver_cost)
    name = f"executive-trip-summary-{operating_today().isoformat()}.pdf"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
