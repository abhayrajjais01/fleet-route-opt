"""The public "Explore demo" form: validation, spam handling, storage, the team alert and who may read the requests."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import settings
from app.core.security import hash_password
from app.models.demo_request import DemoRequest
from app.models.user import User, UserRole
from tests.conftest import TestingSessionLocal, auth_headers

URL = "/api/v1/demo-requests"
VALID = {
    "full_name": "Asha Rao",
    "email": "Asha.Rao@Example.com",
    "phone": "+91 90287 06683",
    "company": "Rao Logistics",
    "explore_areas": ["ROUTES", "TRACKING"],
    "consent": True,
}


def _rows():
    db = TestingSessionLocal()
    try:
        return db.query(DemoRequest).all()
    finally:
        db.close()


def test_valid_request_is_stored_cleanly(client):
    res = client.post(URL, json={**VALID, "full_name": "  Asha   <b>Rao</b> ", "company": ""})
    assert res.status_code == 201, res.text
    assert res.json() == {"message": "Thanks! Your demo is ready."}
    [row] = _rows()
    assert row.full_name == "Asha Rao"            # markup and extra spaces removed
    assert row.email == "asha.rao@example.com"    # emails are stored lowercase
    assert row.company is None                     # a blank optional field is stored as missing
    assert row.explore_areas == ["ROUTES", "TRACKING"] and row.consent is True


def test_company_is_optional(client):
    body = {k: v for k, v in VALID.items() if k != "company"}
    assert client.post(URL, json=body).status_code == 201


def test_areas_are_optional_and_repeats_dropped(client):
    body = {k: v for k, v in VALID.items() if k != "explore_areas"}
    assert client.post(URL, json=body).status_code == 201
    assert client.post(URL, json={**VALID, "explore_areas": []}).status_code == 201
    assert client.post(URL, json={**VALID, "explore_areas": ["REPORTS", "ROUTES", "REPORTS"]}).status_code == 201
    assert [r.explore_areas for r in _rows()] == [[], [], ["REPORTS", "ROUTES"]]


def test_invalid_input_is_rejected_and_nothing_stored(client):
    cases = [
        {"email": "not-an-email"},
        {"phone": "12345"},                 # too few digits
        {"phone": "call me maybe"},
        {"full_name": "A"},
        {"explore_areas": ["EVERYTHING"]},
        {"explore_areas": "ROUTES"},        # must be a list
        {"consent": False},
    ]
    for change in cases:
        res = client.post(URL, json={**VALID, **change})
        assert res.status_code == 422, (change, res.text)
    assert _rows() == []


def test_consent_message_is_readable(client):
    detail = client.post(URL, json={**VALID, "consent": False}).json()["detail"]
    assert any("agree to be contacted" in d["msg"] for d in detail)


def test_honeypot_is_accepted_but_not_stored(client):
    res = client.post(URL, json={**VALID, "website": "http://spam.example"})
    assert res.status_code == 201
    assert _rows() == []


def test_form_is_rate_limited(client):
    statuses = [client.post(URL, json=VALID).status_code for _ in range(settings.RATE_LIMIT_AUTH_PER_MIN + 2)]
    if settings.RATE_LIMIT_ENABLED:
        assert statuses[0] == 201 and statuses[-1] == 429


def test_only_real_admins_can_list_requests(client):
    client.post(URL, json=VALID)
    client.post(URL, json={**VALID, "full_name": "Second Visitor", "explore_areas": ["REPORTS"]})

    assert client.get(URL).status_code == 401
    dispatcher = auth_headers(client, "real-dispatcher@fleetopt-tests.io", role="DISPATCHER")
    assert client.get(URL, headers=dispatcher).status_code == 403

    admin = auth_headers(client, "real-admin@fleetopt-tests.io", role="ADMIN")
    res = client.get(URL, headers=admin)
    assert res.status_code == 200
    names = [r["full_name"] for r in res.json()]
    assert names == ["Second Visitor", "Asha Rao"]      # newest first
    assert set(res.json()[0]) == {"id", "full_name", "email", "phone", "company", "explore_areas", "created_at"}
    assert res.json()[0]["created_at"].endswith(("Z", "+00:00"))   # always says it is UTC


def test_shared_demo_admin_cannot_read_visitor_details(client):
    client.post(URL, json=VALID)
    db = TestingSessionLocal()
    try:
        db.add(User(email="admin@fleetopt.io", full_name="Demo Admin", role=UserRole.ADMIN,
                    hashed_password=hash_password("password123"), is_active=True))
        db.commit()
    finally:
        db.close()
    token = client.post("/api/v1/auth/login", json={"email": "admin@fleetopt.io", "password": "password123"}).json()["access_token"]
    demo_admin = {"Authorization": f"Bearer {token}"}
    res = client.get(URL, headers=demo_admin)
    assert res.status_code == 403
    assert "shared demo accounts" in res.json()["detail"]
    assert client.delete(f"{URL}/{_rows()[0].id}", headers=demo_admin).status_code == 403
    assert len(_rows()) == 1


# ─── Email alert to the team, retention and deletion ─────────────────────────────────────────────────────────────

class FakeSMTP:
    """Stands in for smtplib.SMTP and records what would have been sent."""
    sent: list = []
    fail = False

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        if FakeSMTP.fail:
            raise OSError("connection refused")
        FakeSMTP.sent.append(message)


@pytest.fixture
def mail(monkeypatch):
    from app.services import mailer
    FakeSMTP.sent, FakeSMTP.fail = [], False
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.fleetopt-tests.io")
    monkeypatch.setattr(settings, "SMTP_FROM", "FleetOps <alerts@fleetopt-tests.io>")
    monkeypatch.setattr(settings, "SMTP_SECURITY", "starttls")
    monkeypatch.setattr(settings, "DEMO_REQUEST_NOTIFY_TO", ["sales@fleetopt-tests.io"])
    return FakeSMTP


def test_team_is_emailed_about_a_new_request(client, mail):
    assert client.post(URL, json=VALID).status_code == 201
    [message] = mail.sent
    assert message["To"] == "sales@fleetopt-tests.io"
    assert message["Subject"] == "New demo request: Asha Rao (Rao Logistics)"
    assert message["Reply-To"] == "Asha Rao <asha.rao@example.com>"       # replying answers the visitor
    body = message.get_content()
    assert "+91 90287 06683" in body and "Route planning, Live tracking" in body and "IST" in body


def test_no_email_when_mail_is_not_configured(client, mail, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    assert client.post(URL, json=VALID).status_code == 201
    assert mail.sent == [] and len(_rows()) == 1


def test_mail_failure_never_loses_the_request(client, mail):
    mail.fail = True
    assert client.post(URL, json=VALID).status_code == 201
    assert len(_rows()) == 1


def test_bots_trigger_no_email(client, mail):
    client.post(URL, json={**VALID, "website": "http://spam.example"})
    assert mail.sent == []


def test_requests_past_retention_are_deleted(client):
    db = TestingSessionLocal()
    try:
        db.add(DemoRequest(full_name="Old Visitor", email="old@fleetopt-tests.io", phone="+91 90000 00000",
                           explore_areas=[], consent=True,
                           created_at=datetime.now(timezone.utc) - timedelta(days=settings.DEMO_REQUEST_RETENTION_DAYS + 1)))
        db.commit()
    finally:
        db.close()
    client.post(URL, json=VALID)
    assert [r.full_name for r in _rows()] == ["Asha Rao"]


def test_admin_can_delete_a_request_on_the_visitors_behalf(client):
    client.post(URL, json=VALID)
    [row] = _rows()
    dispatcher = auth_headers(client, "real-dispatcher@fleetopt-tests.io", role="DISPATCHER")
    assert client.delete(f"{URL}/{row.id}", headers=dispatcher).status_code == 403
    admin = auth_headers(client, "real-admin@fleetopt-tests.io", role="ADMIN")
    assert client.delete(f"{URL}/{row.id}", headers=admin).status_code == 204
    assert _rows() == []
    assert client.delete(f"{URL}/{row.id}", headers=admin).status_code == 404


def test_alert_shows_the_time_in_the_operating_time_zone():
    from app.services.demo_request_alerts import DemoRequestAlert, compose
    # Stored in UTC; SQLite returns it without a zone. 06:48 UTC is 12:18 PM in India.
    subject, body = compose(DemoRequestAlert(full_name="Asha Rao", email="a@fleetopt-tests.io", phone="+91 90287 06683",
                                             company=None, created_at=datetime(2026, 12, 9, 6, 48), explore_areas=[]))
    assert subject == "New demo request: Asha Rao"
    assert "09 Dec 2026, 12:18 PM IST" in body and "No preference" in body
