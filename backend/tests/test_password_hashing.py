"""
test_password_hashing.py - Per-password salts and the upgrade of older hashes

Hashes are pbkdf2_sha256$<iterations>$<salt>$<hash> with a random salt each time. Hashes in the format used before
December 2026 (pbkdf2_sha256$<hex>, salt = SECRET_KEY[:16], 100,000 iterations) still verify and are replaced at the
next successful sign-in or password change, after which SECRET_KEY no longer affects the password.
"""

import base64
import hashlib

import pytest

from app.core import security
from app.core.config import settings
from app.core.security import hash_password, password_needs_rehash, verify_and_update_password, verify_password
from app.models.user import User, UserRole
from tests.conftest import TestingSessionLocal

API = "/api/v1"
PASSWORD = "Correct-Horse-42"


def legacy_hash(password: str) -> str:
    """The pre-December-2026 hash_password, kept here to build stored hashes from older releases."""
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), settings.SECRET_KEY[:16].encode(), 100000)
    return f"pbkdf2_sha256${digest.hex()}"


def _add_user(email: str, hashed: str) -> None:
    db = TestingSessionLocal()
    try:
        db.add(User(email=email, full_name="Legacy User", role=UserRole.DISPATCHER, hashed_password=hashed, is_active=True))
        db.commit()
    finally:
        db.close()


def _stored_hash(email: str) -> str:
    db = TestingSessionLocal()
    try:
        return db.query(User).filter(User.email == email).one().hashed_password
    finally:
        db.close()


def _login(client, email, password):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password})


def test_new_hash_format_has_a_random_salt_and_the_owasp_cost():
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first != second                                   # same password, different salt, different hash
    algorithm, iterations, salt, digest = first.split("$")
    assert algorithm == "pbkdf2_sha256"
    assert int(iterations) == security.PASSWORD_ITERATIONS >= 600_000
    assert len(base64.b64decode(salt)) == 16
    assert base64.b64decode(digest) == hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), base64.b64decode(salt), int(iterations))
    assert first.split("$")[2] != second.split("$")[2]
    assert settings.SECRET_KEY[:16] not in first
    assert not password_needs_rehash(first)


def test_verify_accepts_both_formats_and_rejects_wrong_passwords():
    new, old = hash_password(PASSWORD), legacy_hash(PASSWORD)
    assert verify_password(PASSWORD, new) is True
    assert verify_password(PASSWORD, old) is True
    for stored in (new, old):
        assert verify_password("Correct-Horse-43", stored) is False
        assert verify_password("", stored) is False
        assert verify_and_update_password("wrong", stored) == (False, None)
    assert password_needs_rehash(old)
    ok, upgraded = verify_and_update_password(PASSWORD, old)
    assert ok and upgraded and upgraded.count("$") == 3 and verify_password(PASSWORD, upgraded)
    assert verify_and_update_password(PASSWORD, new) == (True, None)


@pytest.mark.parametrize("stored", [
    "", "plaintext", "bcrypt$2b$12$abc", "pbkdf2_sha256$", "pbkdf2_sha256$not-hex",
    "pbkdf2_sha256$600000$!!!$!!!", "pbkdf2_sha256$lots$c2FsdA==$aGFzaA==", "pbkdf2_sha256$0$c2FsdA==$aGFzaA==",
    "pbkdf2_sha256$600000$$aGFzaA==", "pbkdf2_sha256$1$2$3$4",
])
def test_malformed_hashes_never_match_and_never_raise(stored):
    assert verify_password(PASSWORD, stored) is False


def test_a_lower_iteration_count_is_upgraded_too():
    salt = b"0123456789abcdef"
    weak = "pbkdf2_sha256$100000${}${}".format(
        base64.b64encode(salt).decode(), base64.b64encode(hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), salt, 100000)).decode())
    assert verify_password(PASSWORD, weak) and password_needs_rehash(weak)
    ok, upgraded = verify_and_update_password(PASSWORD, weak)
    assert ok and int(upgraded.split("$")[1]) == security.PASSWORD_ITERATIONS


def test_legacy_hash_is_upgraded_at_sign_in_and_survives_a_secret_key_rotation(client, monkeypatch):
    _add_user("legacy@pw.io", legacy_hash(PASSWORD))

    assert _login(client, "legacy@pw.io", "wrong-password").status_code == 401
    assert _stored_hash("legacy@pw.io") == legacy_hash(PASSWORD)          # a failed attempt changes nothing

    assert _login(client, "legacy@pw.io", PASSWORD).status_code == 200
    upgraded = _stored_hash("legacy@pw.io")
    assert upgraded != legacy_hash(PASSWORD) and not password_needs_rehash(upgraded)
    assert _login(client, "legacy@pw.io", PASSWORD).status_code == 200
    assert _stored_hash("legacy@pw.io") == upgraded                         # not re-hashed on every sign-in

    monkeypatch.setattr(settings, "SECRET_KEY", "a-completely-different-rotated-secret-key-value")
    assert _login(client, "legacy@pw.io", PASSWORD).status_code == 200      # the password no longer depends on it
    assert _login(client, "legacy@pw.io", "wrong-password").status_code == 401


def _session_without_login(email: str) -> dict:
    """A token issued before the upgrade shipped: the account still has its old-format hash."""
    db = TestingSessionLocal()
    try:
        return {"Authorization": f"Bearer {security.issue_token(db.query(User).filter(User.email == email).one())}"}
    finally:
        db.close()


def _change(client, headers, current, new):
    return client.post(f"{API}/auth/change-password", headers=headers, json={"current_password": current, "new_password": new})


def test_legacy_hash_is_upgraded_when_changing_password(client):
    _add_user("changer@pw.io", legacy_hash(PASSWORD))
    headers = _session_without_login("changer@pw.io")

    assert _change(client, headers, "nope", "Another-Pass-9").status_code == 400
    assert _stored_hash("changer@pw.io") == legacy_hash(PASSWORD)          # wrong current password: untouched

    assert _change(client, headers, PASSWORD, PASSWORD).status_code == 400  # refused, but the right password was given
    assert not password_needs_rehash(_stored_hash("changer@pw.io"))
    assert _login(client, "changer@pw.io", PASSWORD).status_code == 200

    res = _change(client, headers, PASSWORD, "Brand-New-Pass-7")
    assert res.status_code == 200
    assert not password_needs_rehash(_stored_hash("changer@pw.io"))
    assert _login(client, "changer@pw.io", "Brand-New-Pass-7").status_code == 200
    assert _login(client, "changer@pw.io", PASSWORD).status_code == 401


def test_unknown_email_still_costs_a_full_hash(client, monkeypatch):
    calls = []
    real = security._pbkdf2
    monkeypatch.setattr(security, "_pbkdf2", lambda *a: calls.append(a[2]) or real(*a))
    assert _login(client, "nobody-here@pw.io", PASSWORD).status_code == 401
    assert calls == [security.PASSWORD_ITERATIONS]
