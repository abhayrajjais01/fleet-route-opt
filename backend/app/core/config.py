from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "AI Fleet Route Optimizer"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_STR: str = "/api/v1"

    # Database: Defaults to SQLite for zero-config local run, seamlessly accepts PostgreSQL
    DATABASE_URL: str = "sqlite:///./fleet_opt.db"

    # Security & JWT
    SECRET_KEY: str = "supersecret_fleet_optimizer_jwt_key_development_only_change_in_production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours

    # Road routing (Track A): "osrm" draws and times routes on the real road network, "estimate" uses the
    # offline haversine model. Point OSRM_URL at a self-hosted OSRM for production traffic.
    ROAD_ROUTING: str = "osrm"
    OSRM_URL: str = "https://router.project-osrm.org"
    OSRM_TIMEOUT_S: float = 6.0
    # Time-of-day congestion (rush hours) applied to every drive time; see services/optimizer/traffic.py.
    TRAFFIC_MODEL: bool = True
    # Local time zone of the operation: report dates and delivery windows are in this zone.
    OPERATING_TIMEZONE: str = "Asia/Kolkata"
    # Live GPS: positions older than this are not shown as live; pings closer together than this are dropped.
    GPS_FRESH_MINUTES: int = 5
    GPS_MIN_INTERVAL_S: int = 10
    # Demo data at start-up: "true" adds the demo network and a played-out working day when missing; "reset" wipes the
    # database first (demo deployments only, and only for one deploy: leave it on and every restart wipes the data).
    SEED_DEMO_DATA: str = "false"
    # Where hubs and delivery points may be: (south, north, west, east) in degrees. Mainland India and its islands.
    SERVICE_AREA_NAME: str = "India"
    SERVICE_AREA_BOUNDS: List[float] = [6.5, 37.5, 68.0, 97.5]
    # Address search (geocoding). The public Nominatim server allows about one request a second; point this at a
    # self-hosted Nominatim for heavier use. Results are limited to these countries.
    GEOCODER_URL: str = "https://nominatim.openstreetmap.org/search"
    GEOCODER_COUNTRIES: str = "in"
    GEOCODER_USER_AGENT: str = "FleetOps-RouteOptimizer/1.0 (+https://fleet-route-opt.vercel.app)"

    # Outgoing email (SMTP). Any provider works: Resend, Brevo, Amazon SES, Zoho, or Gmail with an app password.
    # Unset SMTP_HOST = no email is sent (the app still works; new demo requests wait in the admin list).
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_SECURITY: str = "starttls"          # "starttls" (port 587), "ssl" (port 465) or "none" (local test servers)
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""                      # e.g. "FleetOps <alerts@yourdomain.com>"; must be allowed by the provider
    SMTP_TIMEOUT_S: float = 10.0
    # Who is emailed when someone fills in the public "Explore demo" form. Empty = nobody.
    DEMO_REQUEST_NOTIFY_TO: List[str] = []
    # Demo requests older than this are deleted. The public privacy notice (/privacy) promises 12 months.
    DEMO_REQUEST_RETENTION_DAYS: int = 365
    # The public site, for links in emails.
    PUBLIC_SITE_URL: str = "https://fleet-route-opt.vercel.app"

    # CORS Whitelist
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "https://fleet-route-opt.vercel.app",
    ]

    # Only this project's Vercel deployments (production and previews), not every *.vercel.app site.
    BACKEND_CORS_ORIGIN_REGEX: str = r"https://fleet-route-opt(-[a-z0-9-]+)?\.vercel\.app"

    # API hardening (Week 14, Track B) - see app/core/http_security.py
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MIN: int = 10        # login / register attempts per client
    RATE_LIMIT_AI_PER_MIN: int = 60          # copilot, disruption agent, RAG search
    RATE_LIMIT_EXPORT_PER_MIN: int = 20      # CSV / PDF generation
    RATE_LIMIT_DEFAULT_PER_MIN: int = 600    # everything else under /api/v1
    TRUST_PROXY_HEADERS: bool = False        # true only behind the bundled Nginx, which sets X-Real-IP
    MAX_REQUEST_BYTES: int = 10 * 1024 * 1024
    # POST /auth/seed-demo-users creates accounts with a published password. Unset = on in development, off in
    # production (APP_ENV=production); set true/false to override.
    DEMO_ACCOUNTS_ENABLED: Optional[bool] = None

    @property
    def email_enabled(self) -> bool:
        return bool(self.SMTP_HOST and self.SMTP_FROM)

    @property
    def demo_accounts_enabled(self) -> bool:
        if self.DEMO_ACCOUNTS_ENABLED is not None:
            return self.DEMO_ACCOUNTS_ENABLED
        return self.APP_ENV != "production"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()
