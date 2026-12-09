"""
security.py - Security, Cryptography & Role-Based Access Control (RBAC)

This file implements core security functionality:
1. PBKDF2-HMAC-SHA256 password hashing (random per-password salt, 600,000 iterations) & verification, with
   transparent upgrade of older hashes at sign-in.
2. JSON Web Token (JWT) encoding, decoding, signature verification, and expiration handling.
3. FastAPI dependency get_current_user() for extracting & verifying incoming Bearer tokens.
4. Declarative RBAC middleware (require_roles) to restrict routes to specific roles (ADMIN, DISPATCHER, DRIVER, FLEET_MANAGER).
"""

import json
import base64
import binascii
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List, Callable, Tuple
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.user import User, UserRole
from app.schemas.auth import TokenPayload

# OAuth2 Password Bearer scheme for extracting "Authorization: Bearer <token>" from HTTP headers
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login",
    auto_error=False
)


# Password hashing: PBKDF2-HMAC-SHA256 with a random salt per password.
# Stored as  pbkdf2_sha256$<iterations>$<salt, base64>$<hash, base64>  so the cost can be raised later without
# breaking existing hashes (they are upgraded at the next sign-in, see verify_and_update_password).
# 600,000 iterations is the OWASP Password Storage Cheat Sheet figure for PBKDF2-HMAC-SHA256 (2023).
PASSWORD_ALGORITHM = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 600_000
PASSWORD_SALT_BYTES = 16
_MAX_ITERATIONS = 10_000_000          # refuse absurd stored costs rather than stall a worker
# Before December 2026 hashes were  pbkdf2_sha256$<hex>  with one salt for everyone (SECRET_KEY[:16]) and
# 100,000 iterations. They still verify, and are re-hashed in the current format at the next successful sign-in.
_LEGACY_ITERATIONS = 100_000


def _pbkdf2(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    """Hashes a password with PBKDF2-HMAC-SHA256, a fresh random 16-byte salt and PASSWORD_ITERATIONS rounds."""
    salt = secrets.token_bytes(PASSWORD_SALT_BYTES)
    digest = _pbkdf2(password, salt, PASSWORD_ITERATIONS)
    return f"{PASSWORD_ALGORITHM}${PASSWORD_ITERATIONS}${_b64(salt)}${_b64(digest)}"


def _check(plain_password: str, hashed_password: str) -> Optional[bool]:
    """
    True / False for a stored hash this module understands, None for one it does not (empty, corrupt, other scheme).
    Comparisons are constant-time (hmac.compare_digest).
    """
    parts = (hashed_password or "").split("$")
    if parts[0] != PASSWORD_ALGORITHM:
        return None
    if len(parts) == 2:                                    # legacy: pbkdf2_sha256$<hex>
        try:
            stored = bytes.fromhex(parts[1])
        except ValueError:
            return None
        legacy_salt = settings.SECRET_KEY[:16].encode("utf-8")
        return hmac.compare_digest(_pbkdf2(plain_password, legacy_salt, _LEGACY_ITERATIONS), stored)
    if len(parts) == 4:                                    # current: pbkdf2_sha256$<iterations>$<salt>$<hash>
        try:
            iterations = int(parts[1])
            salt = base64.b64decode(parts[2], validate=True)
            stored = base64.b64decode(parts[3], validate=True)
        except (ValueError, binascii.Error):
            return None
        if not (1 <= iterations <= _MAX_ITERATIONS) or not salt or not stored:
            return None
        return hmac.compare_digest(_pbkdf2(plain_password, salt, iterations), stored)
    return None


def password_needs_rehash(hashed_password: str) -> bool:
    """True when a stored hash is in the legacy format or uses fewer iterations than PASSWORD_ITERATIONS."""
    parts = (hashed_password or "").split("$")
    if len(parts) != 4 or parts[0] != PASSWORD_ALGORITHM:
        return True
    try:
        return int(parts[1]) < PASSWORD_ITERATIONS
    except ValueError:
        return True


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Checks a password against a stored hash in the current or the legacy format. Unknown formats never match."""
    return _check(plain_password, hashed_password) is True


def verify_and_update_password(plain_password: str, hashed_password: str) -> Tuple[bool, Optional[str]]:
    """
    Verifies a password and, when it matches a hash that is outdated (legacy format, lower cost), also returns a fresh
    hash for the caller to store. Returns (matches, new_hash_or_None).
    """
    if not verify_password(plain_password, hashed_password):
        return False, None
    return True, (hash_password(plain_password) if password_needs_rehash(hashed_password) else None)


# Verified against when no account matches the email, so an unknown email costs as much time as a wrong password and
# login response times do not reveal which accounts exist.
_TIMING_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_user_password(user: Optional[User], plain_password: str, db: Session) -> bool:
    """
    Sign-in check for an account that may not exist. On success with an outdated hash, the account's hash is replaced
    in the current format and the session is committed (transparent upgrade), so call it before staging other changes.
    """
    if user is None:
        verify_password(plain_password, _TIMING_DUMMY_HASH)
        return False
    ok, new_hash = verify_and_update_password(plain_password, user.hashed_password)
    if ok and new_hash:
        user.hashed_password = new_hash
        db.commit()
    return ok


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """
    Generates a cryptographically signed JWT access token.
    Contains standard claims: sub (subject/email), user_id, role, exp (expiration timestamp).
    """
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode["exp"] = int(expire.timestamp())

    try:
        from jose import jwt
        return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    except (ImportError, Exception):
        # Native Python fallback if python-jose is unavailable
        header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).decode().rstrip("=")
        payload = base64.urlsafe_b64encode(json.dumps(to_encode).encode()).decode().rstrip("=")
        signature = hmac.new(settings.SECRET_KEY.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
        sig_str = base64.urlsafe_b64encode(signature).decode().rstrip("=")
        return f"{header}.{payload}.{sig_str}"


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Decodes and validates a signed JWT token.
    Verifies HMAC-SHA256 signature against SECRET_KEY and checks expiration timestamp.
    """
    try:
        from jose import jwt, JWTError
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except (ImportError, Exception):
        try:
            parts = token.split(".")
            if len(parts) != 3:
                return None
            header_b64, payload_b64, sig_b64 = parts
            expected_sig = hmac.new(
                settings.SECRET_KEY.encode(),
                f"{header_b64}.{payload_b64}".encode(),
                hashlib.sha256
            ).digest()
            actual_sig = base64.urlsafe_b64decode(sig_b64 + "=" * (-len(sig_b64) % 4))
            if not hmac.compare_digest(expected_sig, actual_sig):
                return None
            payload_json = base64.urlsafe_b64decode(payload_b64 + "=" * (-len(payload_b64) % 4)).decode()
            payload = json.loads(payload_json)
            if "exp" in payload and payload["exp"] < datetime.now(timezone.utc).timestamp():
                return None
            return payload
        except Exception:
            return None


def issue_token(user: User) -> str:
    """Access token for a user. `tv` ties it to the current password: changing the password ends older sessions."""
    return create_access_token({"sub": user.email, "role": user.role.value, "tv": user.token_version or 0})


PASSWORD_CHANGE_REQUIRED = "Change your temporary password before continuing."


def get_signed_in_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
) -> User:
    """
    FastAPI Dependency: Resolves and validates the active User object from the JWT Bearer token, including accounts
    that still have to replace a temporary password. Only for the profile and change-password endpoints.
    Raises 401 Unauthorized if token is missing, invalid, expired, or older than the last password change.
    Raises 403 Forbidden if user account is deactivated.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception

    payload = decode_access_token(token)
    if not payload:
        raise credentials_exception

    email: Optional[str] = payload.get("sub")
    if not email:
        raise credentials_exception

    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    if not user:
        raise credentials_exception
    if payload.get("tv", 0) != (user.token_version or 0):
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive"
        )
    return user


def get_current_user(user: User = Depends(get_signed_in_user)) -> User:
    """
    FastAPI Dependency: The signed-in user, for every ordinary endpoint.
    Raises 403 Forbidden until a temporary password has been replaced.
    """
    if user.must_change_password:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=PASSWORD_CHANGE_REQUIRED)
    return user


def get_optional_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
) -> Optional[User]:
    """The signed-in user when a valid token is sent, else None (Week 14: lets admins register privileged users)."""
    if not token:
        return None
    try:
        return get_current_user(get_signed_in_user(token, db))
    except HTTPException:
        return None


def require_roles(allowed_roles: List[UserRole]) -> Callable[[User], User]:
    """
    FastAPI Dependency Factory for Role-Based Access Control (RBAC).
    
    Example Usage:
        @router.post("/vehicles", dependencies=[Depends(require_roles([UserRole.ADMIN, UserRole.FLEET_MANAGER]))])
        def create_vehicle(...):
            ...
    """
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation not permitted. Required role: {[r.value for r in allowed_roles]}, user has: {current_user.role.value}"
            )
        return current_user
    return role_checker
