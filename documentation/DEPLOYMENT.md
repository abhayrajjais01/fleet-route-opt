# Deployment Runbook

How to deploy, configure, seed and operate the FleetOps backend and frontend. For day-to-day use of the app see
[USER_MANUAL.md](USER_MANUAL.md); for security settings see [SECURITY_AUDIT.md](SECURITY_AUDIT.md).

## 1. What runs

| Service | Image / command | Port | Notes |
|---|---|---|---|
| `db` | PostgreSQL 16 | 5432 | Any PostgreSQL 13+ works. SQLite (`sqlite:///./fleet_opt.db`) is for local development only. |
| `backend` | `backend/Dockerfile` (multi-stage, non-root) → uvicorn | 8000 | Waits for the database, applies the Alembic migrations, optionally seeds demo data. |
| `frontend` | `frontend/Dockerfile` → Nginx | 80 | Serves the built app and proxies `/api` to the backend (same origin, no CORS needed). |
| OSRM (optional) | `ghcr.io/project-osrm/osrm-backend` | 5000 | Road routing. Without it the API uses the public demo server or the offline estimate. |

## 2. Quick start (everything on one machine)

```bash
cp backend/.env.example backend/.env      # then edit SECRET_KEY at least
SECRET_KEY="$(openssl rand -hex 32)" docker compose up --build
```

Open http://localhost. The compose file seeds the demo network (`SEED_DEMO_DATA=true`); turn that off for real data.

## 3. Configuration (backend environment)

| Variable | Default | Production value |
|---|---|---|
| `APP_ENV` | `development` | `production` (turns off demo-account seeding through the API) |
| `DATABASE_URL` | SQLite file | `postgresql+psycopg2://user:pass@host:5432/fleet_opt` |
| `SECRET_KEY` | development key | a long random value (`openssl rand -hex 32`); rotating it signs everyone out. Before rotating, check that no password hashes in the old format remain (section 7.1): those are salted with this key and would stop working |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 1440 | shorter if devices are shared |
| `BACKEND_CORS_ORIGINS` | localhost + Vercel | only the origins that serve the frontend (not needed behind the bundled Nginx) |
| `TRUST_PROXY_HEADERS` | `False` | `True` only behind the bundled Nginx (it sets `X-Real-IP`) |
| `RATE_LIMIT_*` | see `.env.example` | per worker; scale limits with `WEB_CONCURRENCY` |
| `ROAD_ROUTING` | `osrm` | `osrm` (or `estimate` for air-gapped installs) |
| `OSRM_URL` | public demo server | your own OSRM, e.g. `http://osrm:5000` |
| `OSRM_TIMEOUT_S` | 6 | 2–3 for a server on the same network |
| `TRAFFIC_MODEL` | `True` | `True` |
| `ANTHROPIC_API_KEY` | unset | optional: enables the Claude planner for the Optimization Agent |
| `SEED_DEMO_DATA` | `false` | `false` (`true` on a demo deployment; `reset` for one deploy to start the demo over) |
| `WEB_CONCURRENCY` | 2 | about 2 × CPU cores |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` | unset (no email) | any SMTP provider (Resend, Brevo, Amazon SES, Zoho, Gmail app password); `SMTP_FROM` on a domain the provider has verified |
| `DEMO_REQUEST_NOTIFY_TO` | `[]` | JSON list of who is emailed for each new "Explore demo" request, e.g. `["you@yourdomain.com"]` |
| `DEMO_REQUEST_RETENTION_DAYS` | 365 | keep in step with the privacy notice at `/privacy`, which says 12 months |
| `PUBLIC_SITE_URL` | Vercel URL | the public site's address, used for links in emails |

Frontend build arguments: `VITE_API_URL` (empty behind Nginx, else the API origin), `VITE_DEMO_MODE`
(`false` hides demo mode on the login page) and `VITE_CONTACT_EMAIL` (the address the privacy notice gives for
questions and deletion requests; without it the notice asks people to reply to any FleetOps email).

## 4. Database

- **Schema migrations** (Alembic, `backend/migrations/`) are applied on every start, however the server is started
  (the Docker entrypoint, plain `uvicorn`, or the demo seeder), so the schema always matches the code. With several
  workers or instances, a PostgreSQL advisory lock lets one migrate while the others wait. A failed migration stops
  start-up rather than serving requests against the wrong schema. The first revision, `0001_baseline`, also adopts
  databases made before Alembic (by `create_all()`): it adds what they lack and keeps every row.
- **Changing a model** means adding a migration in the same pull request:
  ```bash
  cd backend && source venv/bin/activate                 # alembic is installed in the backend's virtualenv
  alembic revision --autogenerate -m "add vehicle vin"   # drafts migrations/versions/<date>_<id>_add_vehicle_vin.py
  # read and fix the draft by hand: autogenerate misses renames and data changes
  alembic upgrade head                                   # apply locally; `alembic current` shows the revision
  ```
  `tests/test_migrations.py` fails if the migrations and the models disagree. CI runs it on SQLite and PostgreSQL;
  locally, set `MIGRATION_TEST_POSTGRES_URL` to an empty throwaway PostgreSQL database to include PostgreSQL.
- **Migrations only add** (tables, nullable columns, columns with a server default, enum values), so the previous
  release keeps working against the newer schema and can be redeployed. Removing or renaming something takes two
  releases: stop using it, then drop it once nothing older is deployed. To review the SQL before it runs on a
  production database: `alembic upgrade head --sql`.
- **Demo data**: the Mumbai – Navi Mumbai – Pune network (3 hubs, 6 vehicles, 7 drivers with linked logins, 14
  orders, the demo accounts) and one played-out working day: the morning plan approved, three trucks out, five
  deliveries with signature or code, one failed delivery to redispatch, an afternoon truck planned, and orders still
  to plan (an express dangerous-goods load, two Pune orders whose only truck is in maintenance). Every status comes
  from running the app's own dispatch and transit services, with matching trip events, proofs and audit entries.
  The day is shown as at 10:45 India time (today, or yesterday if seeded earlier). See `app/services/demo_data.py`.
  - **On a server**: set `SEED_DEMO_DATA=true`. The app seeds itself at start-up (however it is started) and only
    adds what is missing, so restarts change nothing.
  - **To start the demo over** (e.g. before a presentation): set `SEED_DEMO_DATA=reset`, deploy once, then set it
    back to `true`. Left on `reset`, every restart wipes the database.
  - **Locally**: `python -m scripts.seed_demo_data` (add missing) or `--reset` (drops **every table** first).
- Never seed or reset a real production database. Take a backup first (below).
- **Backups (PostgreSQL)**: `pg_dump -Fc "$DATABASE_URL" > fleetops-$(date +%F).dump`; restore with
  `pg_restore --clean -d "$DATABASE_URL" fleetops-YYYY-MM-DD.dump`. Schedule daily dumps and keep 14 days.

## 5. Road routing (OSRM)

The API asks OSRM for road distances, drive times and turn-by-turn directions. Results are cached per stop set;
a circuit breaker skips OSRM for 60 s after a failure so an outage costs one timeout, not one per request. The
offline estimate is always the fallback, and every routing response says which source it used
(`distance_source` / `source`).

The public server (`router.project-osrm.org`) has no service guarantee and limits request rates: use it for demos
only. To run your own on the India road network (about 30 minutes and 8 GB RAM to prepare):

```bash
mkdir osrm && cd osrm
# Download an extract for the region you serve from https://download.geofabrik.de/asia/india.html
docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-extract -p /opt/car.lua /data/<region>-latest.osm.pbf
docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-partition /data/<region>-latest.osrm
docker run -t -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-customize /data/<region>-latest.osrm
docker run -d -p 5000:5000 -v "$PWD:/data" ghcr.io/project-osrm/osrm-backend osrm-routed --algorithm mld --max-table-size 250 /data/<region>-latest.osrm
```

Then set `OSRM_URL=http://<host>:5000`. Rebuild the data monthly to pick up new roads.

## 6. Health and monitoring

| Check | Expect |
|---|---|
| `GET /api/v1/health` | `200`: process up |
| `GET /api/v1/ready` | `200` with database status: ready for traffic (use for load-balancer health checks) |
| Logs: `OSRM unavailable (...)` | routing fell back to estimates for 60 s; investigate if it repeats |
| `GET /api/v1/copilot/telemetry` (admin) | agent latency and LLM token usage |
| `python -m scripts.benchmark` | solver, routing, RAG and agent timings against the PRD targets (see PERFORMANCE.md) |

## 7. Release and rollback

1. Run the checks: `cd backend && pytest -q` and `cd frontend && pnpm build`.
2. Back up the database (section 4).
3. Deploy the new images (`docker compose pull && docker compose up -d`, or the platform's deploy).
4. Smoke test: sign in, open Route Planner, optimise sample orders, open Live Tracking.
5. Roll back by redeploying the previous image tag. Migrations only add (section 4), so the previous version keeps
   working against the newer schema; on start-up it logs that the database is newer and leaves it as it is. Restore
   the backup only if data was damaged.
   **Exception:** releases before December 2026 cannot read the current password hash format (section 7.1). Rolling
   back past that release locks out every account that signed in, was created or changed its password since; an
   admin then has to reset those passwords.

### 7.1 Password hashes

Passwords are stored as `pbkdf2_sha256$<iterations>$<salt>$<hash>`: PBKDF2-HMAC-SHA256, a random 16-byte salt per
password and 600,000 iterations (`PASSWORD_ITERATIONS` in `backend/app/core/security.py`). Releases before
December 2026 stored `pbkdf2_sha256$<hex>`, with one salt for every user taken from `SECRET_KEY` and 100,000
iterations. Those hashes still verify, and each one is replaced in the new format the next time its owner signs in
or changes their password. Raising `PASSWORD_ITERATIONS` later upgrades hashes the same way.

Count the hashes still in the old format (the new format has three `$` separators):

```sql
SELECT count(*) FROM users WHERE hashed_password NOT LIKE 'pbkdf2_sha256$%$%$%';
```

Rotate `SECRET_KEY` only when this is `0`. Accounts whose owners never sign in keep the old format; an admin can
issue them a temporary password from the Users page (it is stored in the new format) before the rotation.

## 8. Production checklist

- [ ] `APP_ENV=production`, a random `SECRET_KEY`, `SEED_DEMO_DATA=false`, `VITE_DEMO_MODE=false`
- [ ] PostgreSQL with daily backups, restore tested
- [ ] Own OSRM server (or `ROAD_ROUTING=estimate` if road routing is not wanted)
- [ ] HTTPS in front of Nginx; `TRUST_PROXY_HEADERS=True` only there
- [ ] At least one admin account created, demo accounts absent
- [ ] Email: `SMTP_*` and `DEMO_REQUEST_NOTIFY_TO` set; submit the `/demo` form once and check the alert arrives
- [ ] `VITE_CONTACT_EMAIL` set, and `/privacy` read through: it must match what the deployment really does
