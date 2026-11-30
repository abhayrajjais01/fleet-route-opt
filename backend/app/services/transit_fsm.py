"""
transit_fsm.py - In-Transit Finite State Machine & Telemetry Tracking Service (US-008, Week 6 Track B)

Enforces strict lifecycle state transitions, validates driver check-ins and handovers,
synchronizes vehicle and driver duty states, records forensic audit snapshots, and computes
real-time multi-stop trip execution progress.
"""

from datetime import datetime, timezone
from typing import Dict, Set, Optional, Tuple, Any, List
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.shipment import Shipment, ShipmentStatus
from app.models.fleet import Vehicle, VehicleStatus, Driver, DriverStatus
from app.models.user import User, UserRole
from app.models.audit import AuditAction
from app.schemas.transit import (
    TransitFailureReason,
    TransitTransitionResponse,
    TripFsmProgressResponse,
    TripStopFsmSummary,
)
from app.models.delivery import ProofMethod
from app.services import delivery_proof
from app.services.audit_service import record_audit_event
from app.services import trip_log
from app.models.tracking import TripEventKind


# ─────────────────────────────────────────────────────────────────────────────
# FSM State Transition Graph (Directional & Strict)
# ─────────────────────────────────────────────────────────────────────────────

VALID_FSM_TRANSITIONS: Dict[ShipmentStatus, Set[ShipmentStatus]] = {
    ShipmentStatus.UNASSIGNED: {
        ShipmentStatus.CLUSTERED,
        ShipmentStatus.ASSIGNED,
    },
    ShipmentStatus.CLUSTERED: {
        ShipmentStatus.ASSIGNED,
        ShipmentStatus.UNASSIGNED,
    },
    ShipmentStatus.ASSIGNED: {
        ShipmentStatus.IN_TRANSIT,
        ShipmentStatus.UNASSIGNED,
    },
    ShipmentStatus.IN_TRANSIT: {
        ShipmentStatus.ARRIVED,
        ShipmentStatus.DELIVERED,
        ShipmentStatus.FAILED,
        ShipmentStatus.ASSIGNED,  # E.g. dispatch recalled before delivery
    },
    ShipmentStatus.ARRIVED: {
        ShipmentStatus.DELIVERED,
        ShipmentStatus.FAILED,
        ShipmentStatus.IN_TRANSIT,  # E.g. driver re-routes or temporary detour
    },
    ShipmentStatus.FAILED: {
        ShipmentStatus.UNASSIGNED,  # Return to depot for re-clustering/re-routing
        ShipmentStatus.ASSIGNED,    # Re-assigned to recovery vehicle
    },
    # Terminal State: DELIVERED cannot transition to any other status
    ShipmentStatus.DELIVERED: set(),
}


def driver_for_user(db: Session, user: User) -> Optional[Driver]:
    """
    The driver profile behind a login: the explicit account link, else an exact (case-insensitive) name match with
    a profile that is not linked to any account. A profile linked to someone else is never matched by name.
    """
    linked = db.query(Driver).filter(Driver.user_id == user.id).first()
    if linked:
        return linked
    return (
        db.query(Driver)
        .filter(Driver.user_id.is_(None), func.lower(func.trim(Driver.full_name)) == user.full_name.strip().lower())
        .first()
    )


def ensure_driver_may_act(db: Session, actor: User, shipment: Shipment, refusal: Optional[str] = None) -> None:
    """Drivers may only act on shipments on their own vehicle. Other roles are limited by the endpoint's RBAC."""
    if actor.role != UserRole.DRIVER:
        return
    driver = driver_for_user(db, actor)
    if not driver or driver.current_vehicle_id is None or driver.current_vehicle_id != shipment.assigned_vehicle_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=refusal or f"Driver '{actor.full_name}' is not authorized for shipment {shipment.tracking_number}: it is not on their vehicle.",
        )


class TransitFSMService:
    """
    Finite State Machine controller managing the lifecycle of customer consignments
    and synchronizing fleet telemetry during trip execution.
    """

    @staticmethod
    def validate_transition(current: ShipmentStatus, target: ShipmentStatus) -> None:
        """
        Validates if target state is a permissible transition from current state.
        Raises HTTPException 400 Bad Request if illegal.
        """
        if current == target:
            return

        allowed = VALID_FSM_TRANSITIONS.get(current, set())
        if target not in allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Illegal FSM transition: Cannot move shipment from '{current.value}' to '{target.value}'. "
                    f"Permissible next states: {[s.value for s in allowed] or ['None (Terminal State)']}"
                ),
            )

    @classmethod
    def depart_shipment(
        cls,
        db: Session,
        shipment_id: int,
        actor: User,
        vehicle_id: Optional[int] = None,
        notes: Optional[str] = None,
    ) -> TransitTransitionResponse:
        """
        Transitions shipment ASSIGNED -> IN_TRANSIT.
        Synchronizes assigned Vehicle status to IN_TRANSIT and Driver to ON_TRIP.
        Validates dispatcher authority for vehicle reassignment and driver assignment integrity.
        Preserves true prior vehicle assignment in the immutable audit trail before snapshot.
        """
        shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
        if not shipment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")

        old_status = shipment.status
        old_vehicle_id = shipment.assigned_vehicle_id

        # Restrict reassignment to authorized dispatchers (ADMIN, FLEET_MANAGER, DISPATCHER)
        if vehicle_id is not None and vehicle_id != old_vehicle_id:
            if actor.role not in {UserRole.ADMIN, UserRole.FLEET_MANAGER, UserRole.DISPATCHER}:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Drivers cannot reassign shipments to another vehicle during departure. Reassignment requires Dispatcher or Fleet Manager authorization.",
                )

            new_vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
            if not new_vehicle:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Vehicle {vehicle_id} not found.")
            if new_vehicle.current_status in {VehicleStatus.MAINTENANCE, VehicleStatus.DECOMMISSIONED}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot depart shipment with vehicle {new_vehicle.plate_number}: Vehicle is currently in '{new_vehicle.current_status.value}' status.",
                )
            shipment.assigned_vehicle_id = vehicle_id
            shipment.route_sequence = None

        if not shipment.assigned_vehicle_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot depart shipment: No vehicle assigned. Assign a vehicle before departing.",
            )

        assigned_veh = db.query(Vehicle).filter(Vehicle.id == shipment.assigned_vehicle_id).first()
        if not assigned_veh:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Assigned vehicle {shipment.assigned_vehicle_id} not found.")
        if assigned_veh.current_status in {VehicleStatus.MAINTENANCE, VehicleStatus.DECOMMISSIONED}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot depart shipment: Assigned vehicle {assigned_veh.plate_number} is in '{assigned_veh.current_status.value}' status.",
            )

        # Validate driver-to-vehicle authorization
        ensure_driver_may_act(db, actor, shipment,
                              f"Driver '{actor.full_name}' is not authorized to depart vehicle {assigned_veh.plate_number}.")

        target_status = ShipmentStatus.IN_TRANSIT
        cls.validate_transition(shipment.status, target_status)

        shipment.status = target_status

        if shipment.assigned_vehicle_id != old_vehicle_id:
            from app.services.dispatch_plan import check_hazmat
            db.flush()
            try:
                check_hazmat(db, shipment.assigned_vehicle_id)
            except HTTPException:
                db.rollback()
                raise

        # Synchronize vehicle & driver
        if assigned_veh.current_status == VehicleStatus.AVAILABLE:
            assigned_veh.current_status = VehicleStatus.IN_TRANSIT

        driver = db.query(Driver).filter(Driver.current_vehicle_id == shipment.assigned_vehicle_id).first()
        if driver and driver.status == DriverStatus.ON_DUTY:
            driver.status = DriverStatus.ON_TRIP

        trip_log.record(db, shipment, TripEventKind.DEPART, note=notes)   # Track A: real trip timings

        detail_msg = f"Dispatched for delivery (IN_TRANSIT) with vehicle {assigned_veh.plate_number}"
        if notes:
            detail_msg += f". Notes: {notes}"

        # Preserve the true prior vehicle in before_state
        record_audit_event(
            db=db,
            actor=actor,
            action_type=AuditAction.STATUS_CHANGE,
            entity_type="Shipment",
            entity_id=shipment.id,
            details=detail_msg,
            before_state={"status": old_status.value, "vehicle_id": old_vehicle_id},
            after_state={"status": target_status.value, "vehicle_id": shipment.assigned_vehicle_id, "notes": notes},
        )

        db.commit()
        db.refresh(shipment)

        return TransitTransitionResponse(
            shipment_id=shipment.id,
            tracking_number=shipment.tracking_number,
            previous_status=old_status,
            current_status=shipment.status,
            assigned_vehicle_id=shipment.assigned_vehicle_id,
            actor_name=actor.full_name,
            actor_role=actor.role.value,
            timestamp=datetime.now(timezone.utc),
            details=detail_msg,
            metadata={"notes": notes, "vehicle_id": shipment.assigned_vehicle_id, "previous_vehicle_id": old_vehicle_id},
        )

    @classmethod
    def arrive_at_stop(
        cls,
        db: Session,
        shipment_id: int,
        actor: User,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        notes: Optional[str] = None,
    ) -> TransitTransitionResponse:
        """
        Transitions shipment IN_TRANSIT -> ARRIVED.
        Records GPS arrival coordinates and timestamp.
        """
        shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
        if not shipment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")
        ensure_driver_may_act(db, actor, shipment)

        target_status = ShipmentStatus.ARRIVED
        cls.validate_transition(shipment.status, target_status)

        old_status = shipment.status
        shipment.status = target_status

        trip_log.record(db, shipment, TripEventKind.ARRIVE, latitude=latitude, longitude=longitude, note=notes)

        gps_info = f" (GPS: {latitude:.4f}, {longitude:.4f})" if latitude and longitude else ""
        detail_msg = f"Driver checked in as ARRIVED at consignee address '{shipment.destination_address}'{gps_info}"
        if notes:
            detail_msg += f". Notes: {notes}"

        record_audit_event(
            db=db,
            actor=actor,
            action_type=AuditAction.STATUS_CHANGE,
            entity_type="Shipment",
            entity_id=shipment.id,
            details=detail_msg,
            before_state={"status": old_status.value},
            after_state={
                "status": target_status.value,
                "checkin_lat": latitude,
                "checkin_lng": longitude,
                "notes": notes,
            },
        )

        db.commit()
        db.refresh(shipment)

        return TransitTransitionResponse(
            shipment_id=shipment.id,
            tracking_number=shipment.tracking_number,
            previous_status=old_status,
            current_status=shipment.status,
            assigned_vehicle_id=shipment.assigned_vehicle_id,
            actor_name=actor.full_name,
            actor_role=actor.role.value,
            timestamp=datetime.now(timezone.utc),
            details=detail_msg,
            metadata={"checkin_lat": latitude, "checkin_lng": longitude, "notes": notes},
        )

    @classmethod
    def deliver_shipment(
        cls,
        db: Session,
        shipment_id: int,
        recipient_name: str,
        actor: User,
        delivery_code: Optional[str] = None,
        signature: Optional[list] = None,
        notes: Optional[str] = None,
    ) -> TransitTransitionResponse:
        """
        Transitions shipment ARRIVED / IN_TRANSIT -> DELIVERED (Terminal).
        Needs proof: the customer's delivery code or a drawn signature (services/delivery_proof.py).
        """
        shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
        if not shipment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")
        ensure_driver_may_act(db, actor, shipment)

        target_status = ShipmentStatus.DELIVERED
        cls.validate_transition(shipment.status, target_status)
        if shipment.status == target_status:
            # A replayed request (e.g. an offline queue sent twice): the first proof stands.
            return TransitTransitionResponse(
                shipment_id=shipment.id, tracking_number=shipment.tracking_number, previous_status=shipment.status,
                current_status=shipment.status, assigned_vehicle_id=shipment.assigned_vehicle_id, actor_name=actor.full_name,
                actor_role=actor.role.value, timestamp=datetime.now(timezone.utc), details="Already delivered; nothing changed.")
        method = delivery_proof.verify(db, shipment, delivery_code, signature)

        old_status = shipment.status
        shipment.status = target_status
        delivery_proof.record(db, shipment, method, recipient_name, signature, actor)
        trip_log.record(db, shipment, TripEventKind.DELIVER, note=method.value)

        how = "delivery code verified" if method == ProofMethod.DELIVERY_CODE else "signature captured"
        detail_msg = f"Delivery completed to recipient '{recipient_name}' ({how})"
        if notes:
            detail_msg += f". Handover Notes: {notes}"

        record_audit_event(
            db=db,
            actor=actor,
            action_type=AuditAction.STATUS_CHANGE,
            entity_type="Shipment",
            entity_id=shipment.id,
            details=detail_msg,
            before_state={"status": old_status.value},
            after_state={
                "status": target_status.value,
                "recipient_name": recipient_name,
                "proof": method.value,
                "notes": notes,
            },
        )

        # Check if all shipments for assigned vehicle are now terminal
        if shipment.assigned_vehicle_id:
            cls._check_vehicle_completion(db, shipment.assigned_vehicle_id)

        db.commit()
        db.refresh(shipment)

        return TransitTransitionResponse(
            shipment_id=shipment.id,
            tracking_number=shipment.tracking_number,
            previous_status=old_status,
            current_status=shipment.status,
            assigned_vehicle_id=shipment.assigned_vehicle_id,
            actor_name=actor.full_name,
            actor_role=actor.role.value,
            timestamp=datetime.now(timezone.utc),
            details=detail_msg,
            metadata={
                "recipient_name": recipient_name,
                "proof": method.value,
                "notes": notes,
            },
        )

    @classmethod
    def fail_delivery(
        cls,
        db: Session,
        shipment_id: int,
        reason_code: TransitFailureReason,
        notes: str,
        actor: User,
    ) -> TransitTransitionResponse:
        """
        Transitions shipment IN_TRANSIT / ARRIVED -> FAILED.
        Enforces failure reason categorization and diagnostic incident notes.
        """
        shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
        if not shipment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")
        ensure_driver_may_act(db, actor, shipment)

        target_status = ShipmentStatus.FAILED
        cls.validate_transition(shipment.status, target_status)

        old_status = shipment.status
        shipment.status = target_status

        trip_log.record(db, shipment, TripEventKind.FAIL, note=reason_code.value)

        detail_msg = f"Delivery attempt failed [{reason_code.value}]: {notes}"

        record_audit_event(
            db=db,
            actor=actor,
            action_type=AuditAction.STATUS_CHANGE,
            entity_type="Shipment",
            entity_id=shipment.id,
            details=detail_msg,
            before_state={"status": old_status.value},
            after_state={
                "status": target_status.value,
                "reason_code": reason_code.value,
                "notes": notes,
            },
        )

        if shipment.assigned_vehicle_id:
            cls._check_vehicle_completion(db, shipment.assigned_vehicle_id)

        db.commit()
        db.refresh(shipment)

        return TransitTransitionResponse(
            shipment_id=shipment.id,
            tracking_number=shipment.tracking_number,
            previous_status=old_status,
            current_status=shipment.status,
            assigned_vehicle_id=shipment.assigned_vehicle_id,
            actor_name=actor.full_name,
            actor_role=actor.role.value,
            timestamp=datetime.now(timezone.utc),
            details=detail_msg,
            metadata={"reason_code": reason_code.value, "notes": notes},
        )

    @classmethod
    def redispatch_shipment(
        cls,
        db: Session,
        shipment_id: int,
        actor: User,
        notes: Optional[str] = None,
    ) -> TransitTransitionResponse:
        """
        Transitions FAILED or ASSIGNED shipment -> UNASSIGNED.
        Clears assigned vehicle and returns shipment to unrouted pool.
        """
        shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
        if not shipment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")

        target_status = ShipmentStatus.UNASSIGNED
        cls.validate_transition(shipment.status, target_status)

        old_status = shipment.status
        prev_vehicle = shipment.assigned_vehicle_id

        trip_log.record(db, shipment, TripEventKind.REDISPATCH, note=notes)
        shipment.status = target_status
        shipment.assigned_vehicle_id = None
        shipment.route_sequence = None
        shipment.dispatch_time = None

        detail_msg = f"Redispatched back to unassigned parcel queue from previous status '{old_status.value}'"
        if notes:
            detail_msg += f". Notes: {notes}"

        record_audit_event(
            db=db,
            actor=actor,
            action_type=AuditAction.STATUS_CHANGE,
            entity_type="Shipment",
            entity_id=shipment.id,
            details=detail_msg,
            before_state={"status": old_status.value, "vehicle_id": prev_vehicle},
            after_state={"status": target_status.value, "vehicle_id": None, "notes": notes},
        )

        db.commit()
        db.refresh(shipment)

        return TransitTransitionResponse(
            shipment_id=shipment.id,
            tracking_number=shipment.tracking_number,
            previous_status=old_status,
            current_status=shipment.status,
            assigned_vehicle_id=None,
            actor_name=actor.full_name,
            actor_role=actor.role.value,
            timestamp=datetime.now(timezone.utc),
            details=detail_msg,
            metadata={"previous_vehicle_id": prev_vehicle, "notes": notes},
        )

    @classmethod
    def report_delay(
        cls,
        db: Session,
        shipment_id: int,
        delay_minutes: int,
        reason: str,
        actor: User,
    ) -> TransitTransitionResponse:
        """
        Logs a transit delay for an active shipment without breaking FSM state.
        Records delay minutes and cause in the audit log for SLA tracking.
        """
        shipment = db.query(Shipment).filter(Shipment.id == shipment_id).first()
        if not shipment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")

        if shipment.status not in {ShipmentStatus.ASSIGNED, ShipmentStatus.IN_TRANSIT, ShipmentStatus.ARRIVED}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot report transit delay on shipment with status '{shipment.status.value}'.",
            )
        ensure_driver_may_act(db, actor, shipment)

        trip_log.record(db, shipment, TripEventKind.DELAY, minutes=delay_minutes, note=reason)

        detail_msg = f"Reported transit delay of +{delay_minutes} mins: {reason}"

        record_audit_event(
            db=db,
            actor=actor,
            action_type=AuditAction.STATUS_CHANGE,
            entity_type="Shipment",
            entity_id=shipment.id,
            details=detail_msg,
            before_state={"status": shipment.status.value},
            after_state={
                "status": shipment.status.value,
                "delay_minutes": delay_minutes,
                "delay_reason": reason,
            },
        )

        db.commit()

        return TransitTransitionResponse(
            shipment_id=shipment.id,
            tracking_number=shipment.tracking_number,
            previous_status=shipment.status,
            current_status=shipment.status,
            assigned_vehicle_id=shipment.assigned_vehicle_id,
            actor_name=actor.full_name,
            actor_role=actor.role.value,
            timestamp=datetime.now(timezone.utc),
            details=detail_msg,
            metadata={"delay_minutes": delay_minutes, "delay_reason": reason},
        )

    @classmethod
    def get_vehicle_trip_fsm_progress(cls, db: Session, vehicle_id: int) -> TripFsmProgressResponse:
        """
        Calculates real-time multi-stop trip progress for a given vehicle manifest.
        Aggregates stop counts across FSM lifecycle states.
        """
        vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
        if not vehicle:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Vehicle {vehicle_id} not found.")

        driver = db.query(Driver).filter(Driver.current_vehicle_id == vehicle_id).first()

        # Fetch all shipments currently or recently assigned to this vehicle
        shipments = (
            db.query(Shipment)
            .filter(Shipment.assigned_vehicle_id == vehicle_id)
            .order_by(Shipment.route_sequence.is_(None), Shipment.route_sequence, Shipment.id)
            .all()
        )

        total_stops = len(shipments)
        completed_stops = sum(1 for s in shipments if s.status == ShipmentStatus.DELIVERED)
        failed_stops = sum(1 for s in shipments if s.status == ShipmentStatus.FAILED)
        in_transit_stops = sum(1 for s in shipments if s.status == ShipmentStatus.IN_TRANSIT)
        arrived_stops = sum(1 for s in shipments if s.status == ShipmentStatus.ARRIVED)
        pending_stops = sum(1 for s in shipments if s.status in {ShipmentStatus.ASSIGNED, ShipmentStatus.CLUSTERED})

        trip_pct = (completed_stops / total_stops * 100.0) if total_stops > 0 else 0.0

        # Current stop index: first non-terminal stop
        current_idx = 0
        for i, s in enumerate(shipments):
            if s.status not in {ShipmentStatus.DELIVERED, ShipmentStatus.FAILED}:
                current_idx = i
                break
        else:
            current_idx = max(0, total_stops - 1)

        is_active = vehicle.current_status == VehicleStatus.IN_TRANSIT or any(
            s.status in {ShipmentStatus.IN_TRANSIT, ShipmentStatus.ARRIVED, ShipmentStatus.ASSIGNED}
            for s in shipments
        )

        stop_summaries = [
            TripStopFsmSummary(
                id=s.id,
                tracking_number=s.tracking_number,
                customer_name=s.customer_name,
                destination_address=s.destination_address,
                latitude=s.latitude,
                longitude=s.longitude,
                status=s.status,
                priority=s.priority,
                weight_kg=s.weight_kg,
                time_window_start=s.time_window_start,
                time_window_end=s.time_window_end,
                stop_sequence=idx + 1,
            )
            for idx, s in enumerate(shipments)
        ]

        return TripFsmProgressResponse(
            vehicle_id=vehicle.id,
            vehicle_name=vehicle.name,
            plate_number=vehicle.plate_number,
            vehicle_status=vehicle.current_status.value,
            driver_id=driver.id if driver else None,
            driver_name=driver.full_name if driver else None,
            driver_status=driver.status.value if driver else None,
            total_stops=total_stops,
            completed_stops=completed_stops,
            failed_stops=failed_stops,
            in_transit_stops=in_transit_stops,
            arrived_stops=arrived_stops,
            pending_stops=pending_stops,
            current_stop_index=current_idx,
            trip_progress_pct=round(trip_pct, 1),
            is_trip_active=is_active,
            stops=stop_summaries,
        )

    @classmethod
    def _check_vehicle_completion(cls, db: Session, vehicle_id: int) -> None:
        """
        If all shipments assigned to this vehicle are terminal (DELIVERED or FAILED),
        transitions vehicle to AVAILABLE and driver to ON_DUTY.
        """
        db.flush()      # sessions don't autoflush: the stop just closed must count as closed
        remaining = (
            db.query(Shipment)
            .filter(
                Shipment.assigned_vehicle_id == vehicle_id,
                Shipment.status.notin_([ShipmentStatus.DELIVERED, ShipmentStatus.FAILED]),
            )
            .count()
        )
        if remaining == 0:
            vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
            if vehicle and vehicle.current_status == VehicleStatus.IN_TRANSIT:
                vehicle.current_status = VehicleStatus.AVAILABLE

            driver = db.query(Driver).filter(Driver.current_vehicle_id == vehicle_id).first()
            if driver and driver.status == DriverStatus.ON_TRIP:
                driver.status = DriverStatus.ON_DUTY
