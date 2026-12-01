"""Password hashing and JWT issuance/verification.

Hashing uses the ``bcrypt`` library directly rather than going through
``passlib``. ``passlib`` 1.7.4 reads ``bcrypt.__about__.__version__`` to detect
its backend, but that attribute was removed in bcrypt >= 4.1, so the passlib
bcrypt backend raises on import under modern bcrypt. Calling bcrypt directly is
the maintained path and keeps the spec's "bcrypt" choice intact. bcrypt also
hard-limits inputs to 72 bytes, so we truncate explicitly (the documented,
expected behaviour) before hashing/verifying.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import bcrypt
from jose import JWTError, jwt

from app.config import settings

ALGORITHM = "HS256"
_BCRYPT_MAX_BYTES = 72


def _prepare(password: str) -> bytes:
    """Encode and truncate to bcrypt's 72-byte limit (truncates on a byte
    boundary, never mid-multibyte-character)."""
    raw = password.encode("utf-8")
    if len(raw) <= _BCRYPT_MAX_BYTES:
        return raw
    truncated = raw[:_BCRYPT_MAX_BYTES]
    # Drop a trailing partial UTF-8 sequence so we never emit invalid bytes.
    return truncated.decode("utf-8", errors="ignore").encode("utf-8")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prepare(password), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(_prepare(password), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        # Malformed/foreign hash — treat as a failed verification, never raise.
        return False


def create_access_token(*, member_id: UUID, workspace_id: UUID) -> str:
    """Issue a bearer JWT. Payload: ``sub`` = member id, ``ws`` = workspace id."""
    expire = datetime.now(UTC) + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(member_id),
        "ws": str(workspace_id),
        "exp": expire,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Decode + verify a token. Returns the claims dict, or ``None`` if invalid
    (bad signature, expired, or malformed)."""
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except JWTError:
        return None
