"""Password hashing, JWT tokens and code/payload generators.

Password hashing uses :func:`hashlib.pbkdf2_hmac` directly so the project has
no native build dependencies (bcrypt/argon2 wheels) — it works identically on
SQLite and PostgreSQL deployments.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from app.core.config import settings

# ── time helpers ─────────────────────────────────────────────────────────────


def utcnow() -> datetime:
    """Naive UTC timestamp — stored uniformly in SQLite & PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value: datetime | None) -> str | None:
    """Serialise a naive UTC datetime as an ISO-8601 string with a ``Z``."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.isoformat() + "Z"


# ── password hashing ─────────────────────────────────────────────────────────

_ALGO = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    iterations = settings.password_pbkdf2_iterations
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"{_ALGO}${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, iterations, salt_hex, hash_hex = stored.split("$")
        if algo != _ALGO:
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


# ── JWT ──────────────────────────────────────────────────────────────────────

ACCESS = "access"
REFRESH = "refresh"


def _encode(subject: str, token_type: str, expires: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": token_type,
        "iat": now,
        "exp": now + expires,
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(subject: str | int) -> str:
    return _encode(
        str(subject),
        ACCESS,
        timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_refresh_token(subject: str | int) -> str:
    return _encode(
        str(subject),
        REFRESH,
        timedelta(days=settings.refresh_token_expire_days),
    )


def decode_token(token: str) -> dict[str, Any]:
    """Decode & validate a JWT. Raises ``jwt.PyJWTError`` on failure."""
    return jwt.decode(
        token, settings.secret_key, algorithms=[settings.jwt_algorithm]
    )


# ── random code generators ───────────────────────────────────────────────────

_DIGITS = string.digits
_ALNUM = string.ascii_uppercase + string.digits


def _rand(alphabet: str, length: int) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


def generate_otp(length: int = 4) -> str:
    return _rand(_DIGITS, length)


def order_code() -> str:
    return f"ARY-{_rand(_DIGITS, 5)}"


def reservation_code() -> str:
    return f"ARY-R-{_rand(_ALNUM, 6)}"


def ticket_code() -> str:
    return f"ARY-{_rand(_DIGITS, 4)}-{_rand(_DIGITS, 4)}"


def authority_token() -> str:
    return secrets.token_hex(16)


def qr_payload(ticket: str, event_slug: str, showtime_id: int) -> str:
    return f"ARYOTIK|{ticket}|{event_slug}|{showtime_id}"


def payout_reference() -> str:
    return f"PO-{_rand(_ALNUM, 8)}"


def slugify(value: str) -> str:
    value = value.strip().lower()
    out = []
    for ch in value:
        if ch.isalnum():
            out.append(ch)
        elif ch in " -_/":
            out.append("-")
    slug = "".join(out)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-") or secrets.token_hex(4)
