"""
fleet.py - RESTful API Endpoints for Fleet Assets Management (US-002)

This module implements the API handlers for managing distribution hubs, delivery vehicles, and certified drivers.
Endpoints:
- GET /fleet/overview: Real-time aggregate KPI metrics (total vehicles, payload capacity, active drivers, hubs).
- GET/POST/PUT/DELETE /fleet/hubs: Full CRUD operations for distribution hubs.
- GET/POST/PUT/DELETE /fleet/vehicles: Full CRUD operations for fleet vehicles with filtering by type, status, hub.
- GET/POST/PUT/DELETE /fleet/drivers: Full CRUD operations for certified drivers with duty status & shift limit handling.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.core.service_area import require_inside
from app.models.audit import AuditAction
from app.models.user import User, UserRole
from app.services.audit_service import record_audit_event
from app.models.fleet import (
    Hub,
    Vehicle,
    Driver,
    VehicleType,
    VehicleStatus,
    DriverStatus,
)
from app.schemas.fleet import (
    HubCreate,
    HubUpdate,
    HubResponse,
    VehicleCreate,
    VehicleUpdate,
    VehicleResponse,
    DriverCreate,
    DriverUpdate,
    DriverResponse,
    FleetOverviewResponse,
)

router = APIRouter()


# ==================== FLEET OVERVIEW AGGREGATION ==================== #
# Week 14 security audit (Track B): these endpoints were open to anonymous callers. Reading the fleet now needs
# a signed-in user, changing it needs an admin or fleet manager, deleting needs an admin; every change is audited.
FLEET_MANAGERS = require_roles([UserRole.ADMIN, UserRole.FLEET_MANAGER])
ADMINS = require_roles([UserRole.ADMIN])


def _snapshot(obj) -> dict:
    """Column values of an ORM row, for the audit trail's before / after states."""
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in ("created_at", "updated_at")}


@router.get("/overview", response_model=FleetOverviewResponse, summary="Get high-level fleet metrics")
def get_fleet_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Computes aggregate real-time fleet statistics from database tables:
    - Counts of available, in-transit, and maintenance vehicles
    - Counts of on-duty drivers and active hubs
    - Sum of total payload weight capacity (kg) across all operational units
    """
    total_vehicles = db.query(func.count(Vehicle.id)).scalar() or 0
    available_vehicles = (
        db.query(func.count(Vehicle.id))
        .filter(Vehicle.current_status == VehicleStatus.AVAILABLE)
        .scalar()
        or 0
    )
    in_transit_vehicles = (
        db.query(func.count(Vehicle.id))
        .filter(Vehicle.current_status == VehicleStatus.IN_TRANSIT)
        .scalar()
        or 0
    )
    maintenance_vehicles = (
        db.query(func.count(Vehicle.id))
        .filter(Vehicle.current_status == VehicleStatus.MAINTENANCE)
        .scalar()
        or 0
    )

    total_drivers = db.query(func.count(Driver.id)).scalar() or 0
    on_duty_drivers = (
        db.query(func.count(Driver.id))
        .filter(Driver.status.in_([DriverStatus.ON_DUTY, DriverStatus.ON_TRIP]))
        .scalar()
        or 0
    )

    total_hubs = db.query(func.count(Hub.id)).scalar() or 0
    fleet_capacity_kg = db.query(func.sum(Vehicle.max_payload_kg)).scalar() or 0.0

    return {
        "total_vehicles": total_vehicles,
        "available_vehicles": available_vehicles,
        "in_transit_vehicles": in_transit_vehicles,
        "maintenance_vehicles": maintenance_vehicles,
        "total_drivers": total_drivers,
        "on_duty_drivers": on_duty_drivers,
        "total_hubs": total_hubs,
        "fleet_capacity_kg": float(fleet_capacity_kg),
    }


# ==================== HUBS CRUD ENDPOINTS ==================== #
@router.get("/hubs", response_model=List[HubResponse], summary="List all hubs")
def list_hubs(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lists distribution hubs with pagination support (skip & limit)."""
    return db.query(Hub).offset(skip).limit(limit).all()


@router.post("/hubs", response_model=HubResponse, status_code=status.HTTP_201_CREATED, summary="Create a new hub")
def create_hub(
    hub_in: HubCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(FLEET_MANAGERS),
):
    """Registers a new distribution hub facility. Checks for uniqueness of hub code."""
    require_inside(hub_in.latitude, hub_in.longitude, "The hub's location")
    existing = db.query(Hub).filter(Hub.code == hub_in.code).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Hub with code '{hub_in.code}' already exists.",
        )
    hub = Hub(**hub_in.model_dump())
    db.add(hub)
    db.flush()
    record_audit_event(db, current_user, AuditAction.ASSET_CREATED, "Hub", hub.id, f"Created hub {hub.code}",
                       after_state=_snapshot(hub))
    db.commit()
    db.refresh(hub)
    return hub


@router.get("/hubs/{hub_id}", response_model=HubResponse, summary="Get hub by ID")
def get_hub(
    hub_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetches details for a specific hub by ID."""
    hub = db.query(Hub).filter(Hub.id == hub_id).first()
    if not hub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hub not found")
    return hub


@router.put("/hubs/{hub_id}", response_model=HubResponse, summary="Update hub")
def update_hub(
    hub_id: int,
    hub_update: HubUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(FLEET_MANAGERS),
):
    """Updates an existing hub facility by ID."""
    hub = db.query(Hub).filter(Hub.id == hub_id).first()
    if not hub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hub not found")
    
    before = _snapshot(hub)
    update_data = hub_update.model_dump(exclude_unset=True)
    if "latitude" in update_data or "longitude" in update_data:
        require_inside(update_data.get("latitude", hub.latitude), update_data.get("longitude", hub.longitude), "The hub's location")
    for field, value in update_data.items():
        setattr(hub, field, value)
    
    record_audit_event(db, current_user, AuditAction.ASSET_UPDATED, "Hub", hub.id, f"Updated hub {hub.code}: {', '.join(update_data) or 'no changes'}", before_state=before,
                       after_state=_snapshot(hub))
    db.commit()
    db.refresh(hub)
    return hub


@router.delete("/hubs/{hub_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete hub")
def delete_hub(
    hub_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMINS),
):
    """Deletes a hub facility by ID."""
    hub = db.query(Hub).filter(Hub.id == hub_id).first()
    if not hub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hub not found")
    record_audit_event(db, current_user, AuditAction.ASSET_DELETED, "Hub", hub.id, f"Deleted hub {hub.code}",
                       before_state=_snapshot(hub))
    db.delete(hub)
    db.commit()
    return None


# ==================== VEHICLES CRUD ENDPOINTS ==================== #
@router.get("/vehicles", response_model=List[VehicleResponse], summary="List vehicles with filters")
def list_vehicles(
    status_filter: Optional[VehicleStatus] = Query(None, alias="status"),
    type_filter: Optional[VehicleType] = Query(None, alias="type"),
    hub_id: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lists fleet vehicles with optional filtering by current_status, vehicle_type, or assigned_hub_id."""
    query = db.query(Vehicle)
    if status_filter:
        query = query.filter(Vehicle.current_status == status_filter)
    if type_filter:
        query = query.filter(Vehicle.vehicle_type == type_filter)
    if hub_id:
        query = query.filter(Vehicle.assigned_hub_id == hub_id)
    return query.offset(skip).limit(limit).all()


@router.post("/vehicles", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED, summary="Create vehicle")
def create_vehicle(
    vehicle_in: VehicleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(FLEET_MANAGERS),
):
    """Registers a new vehicle unit in the fleet. Verifies hub existence and license plate uniqueness."""
    hub = db.query(Hub).filter(Hub.id == vehicle_in.assigned_hub_id).first()
    if not hub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assigned Hub does not exist")
    
    existing = db.query(Vehicle).filter(Vehicle.plate_number == vehicle_in.plate_number).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Vehicle with plate '{vehicle_in.plate_number}' already exists.",
        )
    
    vehicle = Vehicle(**vehicle_in.model_dump())
    db.add(vehicle)
    db.flush()
    record_audit_event(db, current_user, AuditAction.ASSET_CREATED, "Vehicle", vehicle.id, f"Registered vehicle {vehicle.plate_number}",
                       after_state=_snapshot(vehicle))
    db.commit()
    db.refresh(vehicle)
    return vehicle


@router.get("/vehicles/{vehicle_id}", response_model=VehicleResponse, summary="Get vehicle by ID")
def get_vehicle(
    vehicle_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetches details for a specific vehicle by ID."""
    vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
    return vehicle


@router.put("/vehicles/{vehicle_id}", response_model=VehicleResponse, summary="Update vehicle")
def update_vehicle(
    vehicle_id: int,
    vehicle_update: VehicleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(FLEET_MANAGERS),
):
    """Updates payload, volume, fuel efficiency, or hub allocation of a vehicle."""
    vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")

    if vehicle_update.assigned_hub_id is not None:
        hub = db.query(Hub).filter(Hub.id == vehicle_update.assigned_hub_id).first()
        if not hub:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assigned Hub does not exist")

    before = _snapshot(vehicle)
    update_data = vehicle_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(vehicle, field, value)

    record_audit_event(db, current_user, AuditAction.ASSET_UPDATED, "Vehicle", vehicle.id, f"Updated vehicle {vehicle.plate_number}: {', '.join(update_data) or 'no changes'}", before_state=before,
                       after_state=_snapshot(vehicle))
    db.commit()
    db.refresh(vehicle)
    return vehicle


@router.delete("/vehicles/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete vehicle")
def delete_vehicle(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMINS),
):
    """Decommissions and removes a vehicle unit from active roster."""
    vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
    record_audit_event(db, current_user, AuditAction.ASSET_DELETED, "Vehicle", vehicle.id, f"Decommissioned vehicle {vehicle.plate_number}",
                       before_state=_snapshot(vehicle))
    db.delete(vehicle)
    db.commit()
    return None


# ==================== DRIVERS CRUD ENDPOINTS ==================== #
@router.get("/drivers", response_model=List[DriverResponse], summary="List drivers with filters")
def list_drivers(
    status_filter: Optional[DriverStatus] = Query(None, alias="status"),
    hub_id: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lists certified drivers with optional status and hub filtering."""
    query = db.query(Driver)
    if status_filter:
        query = query.filter(Driver.status == status_filter)
    if hub_id:
        query = query.filter(Driver.assigned_hub_id == hub_id)
    return query.offset(skip).limit(limit).all()


@router.post("/drivers", response_model=DriverResponse, status_code=status.HTTP_201_CREATED, summary="Create driver")
def create_driver(
    driver_in: DriverCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(FLEET_MANAGERS),
):
    """Registers a certified commercial driver. Checks license uniqueness and hub presence."""
    hub = db.query(Hub).filter(Hub.id == driver_in.assigned_hub_id).first()
    if not hub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assigned Hub does not exist")
    
    existing = db.query(Driver).filter(Driver.license_number == driver_in.license_number).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Driver with license '{driver_in.license_number}' already exists.",
        )
    
    driver = Driver(**driver_in.model_dump())
    db.add(driver)
    db.flush()
    record_audit_event(db, current_user, AuditAction.ASSET_CREATED, "Driver", driver.id, f"Registered driver {driver.full_name}",
                       after_state=_snapshot(driver))
    db.commit()
    db.refresh(driver)
    return driver


@router.get("/drivers/{driver_id}", response_model=DriverResponse, summary="Get driver by ID")
def get_driver(
    driver_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fetches profile for a specific driver by ID."""
    driver = db.query(Driver).filter(Driver.id == driver_id).first()
    if not driver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver not found")
    return driver


@router.put("/drivers/{driver_id}", response_model=DriverResponse, summary="Update driver")
def update_driver(
    driver_id: int,
    driver_update: DriverUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(FLEET_MANAGERS),
):
    """Updates driver shift hours, phone number, duty status, or assigned hub."""
    driver = db.query(Driver).filter(Driver.id == driver_id).first()
    if not driver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver not found")

    if driver_update.assigned_hub_id is not None:
        hub = db.query(Hub).filter(Hub.id == driver_update.assigned_hub_id).first()
        if not hub:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assigned Hub does not exist")

    before = _snapshot(driver)
    update_data = driver_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(driver, field, value)

    record_audit_event(db, current_user, AuditAction.ASSET_UPDATED, "Driver", driver.id, f"Updated driver {driver.full_name}: {', '.join(update_data) or 'no changes'}", before_state=before,
                       after_state=_snapshot(driver))
    db.commit()
    db.refresh(driver)
    return driver


@router.delete("/drivers/{driver_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete driver")
def delete_driver(
    driver_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMINS),
):
    """Removes a driver profile from active roster."""
    driver = db.query(Driver).filter(Driver.id == driver_id).first()
    if not driver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver not found")
    record_audit_event(db, current_user, AuditAction.ASSET_DELETED, "Driver", driver.id, f"Removed driver {driver.full_name}",
                       before_state=_snapshot(driver))
    db.delete(driver)
    db.commit()
    return None
