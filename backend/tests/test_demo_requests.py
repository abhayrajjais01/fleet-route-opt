"""The public "Explore demo" form: validation, spam handling, storage and who may read the requests."""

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
    res = client.get(URL, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert "shared demo accounts" in res.json()["detail"]
