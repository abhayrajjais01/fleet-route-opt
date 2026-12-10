"""
Alembic migrations (backend/migrations): the schema they build must be the schema the models declare, and
databases made by earlier releases (create_all() plus hand-written ALTERs) must upgrade in place without losing data.

Runs on SQLite here. Set MIGRATION_TEST_POSTGRES_URL to an empty, throwaway PostgreSQL database to run the same
checks there too (enum types, time zones, advisory lock).
"""

import os

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

import app.models  # noqa: F401
from app.core.database import Base
from app.core.migrations import current_revision, head_revision, reset_database, upgrade_database

POSTGRES_URL = os.environ.get("MIGRATION_TEST_POSTGRES_URL")


@pytest.fixture(params=["sqlite", "postgresql"])
def blank_engine(request, tmp_path):
    if request.param == "sqlite":
        eng = create_engine(f"sqlite:///{tmp_path / 'migrate.db'}")
    elif POSTGRES_URL:
        eng = create_engine(POSTGRES_URL)
    else:
        pytest.skip("MIGRATION_TEST_POSTGRES_URL not set")
    _wipe(eng)
    yield eng
    _wipe(eng)
    eng.dispose()


def _wipe(eng):
    Base.metadata.drop_all(bind=eng)
    with eng.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        if eng.dialect.name == "postgresql":
            for name in ("userrole", "vehicletype", "vehiclestatus", "licensetype", "driverstatus", "shipmentpriority",
                         "shipmentstatus", "proofmethod", "tripeventkind", "auditaction"):
                conn.execute(text(f"DROP TYPE IF EXISTS {name}"))


def _schema_diff(eng):
    with eng.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True, "compare_server_default": True})
        return compare_metadata(ctx, Base.metadata)


def test_migrations_build_exactly_the_models_schema(blank_engine):
    upgrade_database(blank_engine)
    assert current_revision(blank_engine) == head_revision()
    # A model change without a migration (or a migration that differs from the model) shows up here.
    assert _schema_diff(blank_engine) == []


def test_upgrading_twice_changes_nothing(blank_engine):
    upgrade_database(blank_engine)
    upgrade_database(blank_engine)
    assert current_revision(blank_engine) == head_revision()


def test_database_already_made_by_create_all_is_adopted(blank_engine):
    """The test suite and every pre-Alembic release made tables with create_all(): the baseline takes them as they are."""
    Base.metadata.create_all(bind=blank_engine)
    with blank_engine.begin() as conn:
        conn.execute(text("INSERT INTO hubs (name, code, address, latitude, longitude, contact_phone, operating_hours, "
                          "created_at, updated_at) VALUES ('Andheri', 'HUB-1', 'Andheri East', 19.1, 72.8, '022', "
                          "'06:00 - 22:00', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
    upgrade_database(blank_engine)
    assert current_revision(blank_engine) == head_revision()
    assert _schema_diff(blank_engine) == []
    with blank_engine.connect() as conn:
        assert conn.execute(text("SELECT code FROM hubs")).scalar() == "HUB-1"


def test_older_release_gets_the_columns_added_since(blank_engine):
    """A database from before the hazmat, password-reset and proof-of-delivery work: those columns are added, rows kept."""
    Base.metadata.create_all(bind=blank_engine)
    later = [("drivers", "hazmat_endorsed"), ("users", "must_change_password"), ("users", "token_version"),
             ("users", "reset_requested_at"), ("shipments", "hazard_class"), ("shipments", "delivery_code_attempts")]
    with blank_engine.begin() as conn:
        conn.execute(text("INSERT INTO users (email, hashed_password, full_name, role, is_active, must_change_password, "
                          "token_version, created_at, updated_at) VALUES ('asha@example.com', 'x', 'Asha', 'ADMIN', "
                          "TRUE, FALSE, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        for table, column in later:
            conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
    assert "token_version" not in {c["name"] for c in inspect(blank_engine).get_columns("users")}

    upgrade_database(blank_engine)

    for table, column in later:
        assert column in {c["name"] for c in inspect(blank_engine).get_columns(table)}, f"{table}.{column}"
    assert _schema_diff(blank_engine) == []
    with blank_engine.connect() as conn:
        row = conn.execute(text("SELECT email, token_version, must_change_password FROM users")).one()
    assert (row[0], row[1], bool(row[2])) == ("asha@example.com", 0, False)


def test_postgres_enum_and_time_zone_fixes(blank_engine):
    """PostgreSQL only: an old enum type missing ARRIVED, and a timestamp column created without a time zone."""
    if blank_engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL-specific")
    Base.metadata.create_all(bind=blank_engine)
    with blank_engine.begin() as conn:
        # Rebuild shipmentstatus without ARRIVED, as releases before the ARRIVED status had it.
        conn.execute(text("ALTER TYPE shipmentstatus RENAME TO shipmentstatus_new"))
        conn.execute(text("CREATE TYPE shipmentstatus AS ENUM ('UNASSIGNED','CLUSTERED','ASSIGNED','IN_TRANSIT','DELIVERED','FAILED')"))
        conn.execute(text("ALTER TABLE shipments ALTER COLUMN status TYPE shipmentstatus USING status::text::shipmentstatus"))
        conn.execute(text("DROP TYPE shipmentstatus_new"))
        conn.execute(text("ALTER TABLE users ALTER COLUMN reset_requested_at TYPE TIMESTAMP WITHOUT TIME ZONE"))

    upgrade_database(blank_engine)

    with blank_engine.connect() as conn:
        values = conn.execute(text("SELECT unnest(enum_range(NULL::shipmentstatus))::text")).scalars().all()
        kind = conn.execute(text("SELECT data_type FROM information_schema.columns WHERE table_name='users' "
                                 "AND column_name='reset_requested_at'")).scalar()
    assert "ARRIVED" in values
    assert kind == "timestamp with time zone"
    assert _schema_diff(blank_engine) == []


def test_rollback_to_an_older_release_leaves_a_newer_schema_alone(blank_engine, monkeypatch):
    """After a later release migrated the database, redeploying this one must still start (DEPLOYMENT.md §7)."""
    from app.core import migrations

    warnings = []
    monkeypatch.setattr(migrations.logger, "warning", warnings.append)
    upgrade_database(blank_engine)
    with blank_engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = 'from_a_newer_release'"))
    upgrade_database(blank_engine)          # no error
    assert current_revision(blank_engine) == "from_a_newer_release"
    assert any("newer than this release knows" in w for w in warnings)


def test_reset_rebuilds_an_empty_current_schema(blank_engine):
    upgrade_database(blank_engine)
    with blank_engine.begin() as conn:
        conn.execute(text("INSERT INTO demo_requests (full_name, email, phone, explore_areas, consent, created_at, updated_at) "
                          "VALUES ('Asha', 'asha@example.com', '9876543210', '[]', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
    reset_database(blank_engine)
    assert current_revision(blank_engine) == head_revision()
    with blank_engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM demo_requests")).scalar() == 0


def test_baseline_downgrade_removes_every_table(blank_engine):
    from alembic import command
    from app.core.migrations import alembic_config

    upgrade_database(blank_engine)
    with blank_engine.begin() as conn:
        command.downgrade(alembic_config(conn), "base")
    assert set(inspect(blank_engine).get_table_names()) <= {"alembic_version"}


def _upgrade_in_new_process(url: str) -> None:
    eng = create_engine(url)
    try:
        upgrade_database(eng)
    finally:
        eng.dispose()


def test_servers_starting_together_take_turns(blank_engine):
    """Several server processes start at once (uvicorn workers, a Render redeploy): on PostgreSQL the advisory
    lock lets one migrate while the others wait, then find nothing to do."""
    if blank_engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL-specific")
    import multiprocessing

    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(4) as pool:
        pool.map(_upgrade_in_new_process, [POSTGRES_URL] * 4)     # re-raises any process's error
    assert current_revision(blank_engine) == head_revision()
    assert _schema_diff(blank_engine) == []
