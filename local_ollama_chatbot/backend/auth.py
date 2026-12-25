"""Password hashing and bearer-session authentication."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, status

from . import database

PBKDF2_ITERATIONS = 100_000
SESSION_LIFETIME = timedelta(days=7)


def hash_password(password: str, salt: Optional[bytes] = None) -> tuple[str, str]:
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS
    )
    return password_hash.hex(), salt_bytes.hex()


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    expected_hash = bytes.fromhex(password_hash)
    salt_bytes = bytes.fromhex(salt)
    actual_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS
    )
    return hmac.compare_digest(actual_hash, expected_hash)


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + SESSION_LIFETIME).isoformat()
    database.create_session(token, user_id, expires_at)
    return token


async def get_current_user(
    authorization: Optional[str] = Header(default=None),
) -> dict:
    scheme, separator, token = (authorization or "").partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = database.get_session_user(token.strip())
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session is invalid or has expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return dict(user)


CurrentUser = Depends(get_current_user)
