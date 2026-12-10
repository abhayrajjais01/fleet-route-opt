"""Baseline: the schema as of 9 Dec 2026, when FleetOps moved to Alembic.

Before this, the app ran Base.metadata.create_all() at start-up plus hand-written ALTERs (database.py). So this
revision has to accept three kinds of database and leave each one at the same schema:

1. Empty: every table, index and (PostgreSQL) enum type is created.
2. Made by create_all() on any earlier release: missing tables are created; columns that later releases added
   are added; PostgreSQL enum types get any values they lack; PostgreSQL timestamps declared with a time zone
   but created without one are converted, reading the stored values as UTC (the app only ever wrote UTC).
3. Already current (for example, made by the test suite's create_all()): nothing changes.

The tables are a frozen copy, not an import of app.models: later model changes belong in later revisions.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-09
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _schema() -> sa.MetaData:
    m = sa.MetaData()

    sa.Table(
        "users", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True, autoincrement=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True, index=True),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("ADMIN", "FLEET_MANAGER", "DISPATCHER", "DRIVER", name="userrole"), nullable=False, index=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("token_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("reset_requested_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
    )

    sa.Table(
        "hubs", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("name", sa.String(255), nullable=False, index=True),
        sa.Column("code", sa.String(50), nullable=False, unique=True, index=True),
        sa.Column("address", sa.String(500), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("contact_phone", sa.String(50), nullable=False),
        sa.Column("operating_hours", sa.String(100), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("latitude >= -90.0 AND latitude <= 90.0", name="chk_hub_lat"),
        sa.CheckConstraint("longitude >= -180.0 AND longitude <= 180.0", name="chk_hub_lng"),
    )

    sa.Table(
        "vehicles", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("plate_number", sa.String(50), nullable=False, unique=True, index=True),
        sa.Column("vehicle_type", sa.Enum("VAN", "BOX_TRUCK", "SEMI_TRUCK", "EV", name="vehicletype"), nullable=False),
        sa.Column("max_payload_kg", sa.Float(), nullable=False),
        sa.Column("max_volume_m3", sa.Float(), nullable=False),
        sa.Column("fuel_efficiency_kpl", sa.Float(), nullable=False),
        sa.Column("current_status", sa.Enum("AVAILABLE", "IN_TRANSIT", "MAINTENANCE", "DECOMMISSIONED", name="vehiclestatus"),
                  nullable=False),
        sa.Column("assigned_hub_id", sa.Integer(), sa.ForeignKey("hubs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("current_latitude", sa.Float(), nullable=True),
        sa.Column("current_longitude", sa.Float(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("fuel_efficiency_kpl > 0", name="chk_vehicle_fuel"),
        sa.CheckConstraint("max_payload_kg > 0", name="chk_vehicle_payload"),
        sa.CheckConstraint("max_volume_m3 > 0", name="chk_vehicle_volume"),
        sa.Index("ix_vehicles_hub_status", "assigned_hub_id", "current_status"),
    )

    sa.Table(
        "drivers", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("full_name", sa.String(255), nullable=False, index=True),
        sa.Column("license_number", sa.String(100), nullable=False, unique=True, index=True),
        sa.Column("license_type", sa.Enum("CLASS_A", "CLASS_B", "COMMERCIAL", name="licensetype"), nullable=False),
        sa.Column("phone_number", sa.String(50), nullable=False),
        sa.Column("status", sa.Enum("ON_DUTY", "OFF_DUTY", "ON_TRIP", "RESTING", name="driverstatus"), nullable=False),
        sa.Column("max_driving_hours_per_day", sa.Float(), nullable=False),
        sa.Column("hazmat_endorsed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("assigned_hub_id", sa.Integer(), sa.ForeignKey("hubs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("current_vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("max_driving_hours_per_day > 0 AND max_driving_hours_per_day <= 14", name="chk_driver_hours"),
        sa.Index("ix_drivers_hub_status", "assigned_hub_id", "status"),
    )

    sa.Table(
        "shipments", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("tracking_number", sa.String(50), nullable=False, unique=True, index=True),
        sa.Column("customer_name", sa.String(255), nullable=False, index=True),
        sa.Column("destination_address", sa.String(500), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("weight_kg", sa.Float(), nullable=False),
        sa.Column("volume_m3", sa.Float(), nullable=False),
        sa.Column("time_window_start", sa.String(10), nullable=False),
        sa.Column("time_window_end", sa.String(10), nullable=False),
        sa.Column("hazard_class", sa.String(10), nullable=True),
        sa.Column("priority", sa.Enum("LOW", "STANDARD", "HIGH", "EXPRESS", name="shipmentpriority"), nullable=False, index=True),
        sa.Column("status", sa.Enum("UNASSIGNED", "CLUSTERED", "ASSIGNED", "IN_TRANSIT", "ARRIVED", "DELIVERED", "FAILED",
                                    name="shipmentstatus"), nullable=False, index=True),
        sa.Column("hub_id", sa.Integer(), sa.ForeignKey("hubs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("assigned_vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("dispatch_time", sa.String(5), nullable=True),
        sa.Column("route_sequence", sa.Integer(), nullable=True),
        sa.Column("delivery_code_nonce", sa.String(32), nullable=True),
        sa.Column("delivery_code_attempts", sa.Integer(), server_default="0", nullable=False),
        *_timestamps(),
        sa.CheckConstraint("latitude >= -90.0 AND latitude <= 90.0", name="chk_shipment_lat"),
        sa.CheckConstraint("longitude >= -180.0 AND longitude <= 180.0", name="chk_shipment_lng"),
        sa.CheckConstraint("volume_m3 > 0", name="chk_shipment_volume"),
        sa.CheckConstraint("weight_kg > 0", name="chk_shipment_weight"),
    )

    sa.Table(
        "delivery_proofs", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("shipment_id", sa.Integer(), sa.ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False, unique=True, index=True),
        sa.Column("method", sa.Enum("DELIVERY_CODE", "SIGNATURE", name="proofmethod"), nullable=False),
        sa.Column("recipient_name", sa.String(255), nullable=False),
        sa.Column("signature", sa.Text(), nullable=True),
        sa.Column("captured_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("captured_by_name", sa.String(255), nullable=False),
        *_timestamps(),
    )

    sa.Table(
        "trip_events", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("shipment_id", sa.Integer(), sa.ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.Enum("DEPART", "ARRIVE", "DELIVER", "FAIL", "DELAY", "REDISPATCH", name="tripeventkind"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("minutes", sa.Float(), nullable=True),
        sa.Column("note", sa.String(255), nullable=True),
        sa.Index("ix_trip_events_vehicle_at", "vehicle_id", "at"),
    )

    sa.Table(
        "vehicle_locations", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("drivers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("accuracy_m", sa.Float(), nullable=True),
        sa.Column("speed_kmh", sa.Float(), nullable=True),
        sa.Column("heading", sa.Float(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Index("ix_vehicle_locations_vehicle_time", "vehicle_id", "recorded_at"),
    )

    sa.Table(
        "audit_logs", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("actor_name", sa.String(255), nullable=False),
        sa.Column("actor_role", sa.String(50), nullable=False, index=True),
        sa.Column("action_type", sa.Enum("ASSET_CREATED", "ASSET_UPDATED", "ASSET_DELETED", "STATUS_CHANGE", "ROUTE_MODIFIED",
                                         "COPILOT_OVERRIDE", "DISPATCH_APPROVED", name="auditaction"), nullable=False, index=True),
        sa.Column("entity_type", sa.String(50), nullable=False, index=True),
        sa.Column("entity_id", sa.Integer(), nullable=False, index=True),
        sa.Column("before_state", sa.Text(), nullable=True),
        sa.Column("after_state", sa.Text(), nullable=True),
        sa.Column("details", sa.String(1000), nullable=False),
        *_timestamps(),
    )

    sa.Table(
        "demo_requests", m,
        sa.Column("id", sa.Integer(), primary_key=True, index=True, autoincrement=True),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=False, index=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("company", sa.String(120), nullable=True),
        sa.Column("explore_areas", sa.JSON(), nullable=False),
        sa.Column("consent", sa.Boolean(), nullable=False),
        *_timestamps(),
    )
    return m


def _add_missing_columns(schema: sa.MetaData, existing_tables: set) -> None:
    """Columns later releases added to tables an older create_all() made. Each has a server default or is nullable."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table in schema.sorted_tables:
        if table.name not in existing_tables:
            continue
        present = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name not in present:
                op.add_column(table.name, sa.Column(col.name, col.type, nullable=col.nullable, server_default=col.server_default))


def _add_missing_enum_values(schema: sa.MetaData) -> None:
    """PostgreSQL keeps enum values in the type; create_all() never adds the ones a newer model declares."""
    bind = op.get_bind()
    seen = set()
    for table in schema.sorted_tables:
        for col in table.columns:
            if isinstance(col.type, sa.Enum) and col.type.name not in seen:
                seen.add(col.type.name)
                for value in col.type.enums:
                    # Needs PostgreSQL 12+ inside a transaction; the new value is not used until after commit.
                    bind.execute(sa.text(f"ALTER TYPE {col.type.name} ADD VALUE IF NOT EXISTS '{value}'"))


def _make_timestamps_tz_aware(schema: sa.MetaData) -> None:
    bind = op.get_bind()
    for table in schema.sorted_tables:
        for col in table.columns:
            if isinstance(col.type, sa.DateTime) and col.type.timezone:
                kind = bind.execute(sa.text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = :t AND column_name = :c"
                ), {"t": table.name, "c": col.name}).scalar()
                if kind == "timestamp without time zone":
                    op.alter_column(table.name, col.name, type_=sa.DateTime(timezone=True),
                                    postgresql_using=f"{col.name} AT TIME ZONE 'UTC'")


def upgrade() -> None:
    bind = op.get_bind()
    schema = _schema()
    if op.get_context().as_sql:
        # `alembic upgrade head --sql` has no live database to inspect: print the SQL for an empty one.
        schema.create_all(bind=bind, checkfirst=False)
        return
    existing_tables = set(sa.inspect(bind).get_table_names())

    schema.create_all(bind=bind, checkfirst=True)      # empty or partial database: create what is missing
    _add_missing_columns(schema, existing_tables)
    if bind.dialect.name == "postgresql":
        _add_missing_enum_values(schema)
        _make_timestamps_tz_aware(schema)


def downgrade() -> None:
    _schema().drop_all(bind=op.get_bind(), checkfirst=not op.get_context().as_sql)
