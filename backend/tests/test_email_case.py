"""Email addresses are not case-sensitive: sign-in, password reset requests and duplicate checks ignore capitals."""
from app.core.security import hash_password
from app.models.user import User, UserRole
from tests.conftest import TestingSessionLocal, auth_headers

API = "/api/v1"


def _account(email: str):
    db = TestingSessionLocal()
    db.add(User(email=email, hashed_password=hash_password("password123"), full_name="Primary Dispatch Operator",
                role=UserRole.DISPATCHER, is_active=True))
    db.commit(); db.close()


def test_sign_in_ignores_capitals_and_spaces(client):
    _account("dispatcher@fleetopt-tests.io")
    for typed in ("dispatcher@fleetopt-tests.io", "Dispatcher@fleetopt-tests.io", "DISPATCHER@FLEETOPT-TESTS.IO", "  dispatcher@fleetopt-tests.io "):
        r = client.post(f"{API}/auth/login", json={"email": typed, "password": "password123"})
        assert r.status_code == 200, typed
        token = r.json()["access_token"]
        assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.post(f"{API}/auth/login", json={"email": "Dispatcher@fleetopt-tests.io", "password": "wrong-pass"}).status_code == 401


def test_accounts_created_before_lowercasing_still_sign_in(client):
    _account("Mixed.Case@fleetopt-tests.io")          # stored with capitals by an older version
    r = client.post(f"{API}/auth/login", json={"email": "mixed.case@fleetopt-tests.io", "password": "password123"})
    assert r.status_code == 200
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).status_code == 200


def test_a_second_account_differing_only_by_case_is_refused(client):
    admin = auth_headers(client, "case-admin@fleetopt-tests.io", "ADMIN")
    body = {"email": "New.Driver@fleetopt-tests.io", "password": "Str0ng-pass!", "full_name": "New Driver", "role": "DISPATCHER", "is_active": True}
    created = client.post(f"{API}/users", headers=admin, json=body)
    assert created.status_code == 201 and created.json()["email"] == "new.driver@fleetopt-tests.io"
    again = client.post(f"{API}/users", headers=admin, json={**body, "email": "NEW.DRIVER@fleetopt-tests.io"})
    assert again.status_code == 409
