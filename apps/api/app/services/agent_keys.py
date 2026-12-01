"""API-key issuance + verification for agent members.

Key model (security-critical — see the Phase 2A contract):

* Raw key format ``qf_<prefix>_<secret>`` — ``prefix`` is 8 url-safe chars and is
  a **non-secret** indexed lookup hint; ``secret`` is >=32 bytes of
  ``secrets.token_urlsafe``.
* We store **sha256(raw_key)** as ``api_key.key_hash`` (plus ``prefix``,
  ``scopes``, ``is_active``). API keys are already high-entropy, so a fast
  cryptographic hash is the correct, standard choice (bcrypt is for low-entropy
  human passwords) — and sha256 lets us look the row up by ``prefix`` and then
  do a constant-time compare.
* The raw key is returned **once** at creation and never stored or logged.

Verification: parse the prefix -> single-row lookup by ``prefix`` among active
keys -> ``hmac.compare_digest`` on the hashes -> load the agent member +
workspace -> stamp ``last_used_at``. Any failure returns ``None`` (the caller
turns that into a 401)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import ApiKey, Member

_KEY_PREFIX = "qf"
_PREFIX_LEN = 8  # chars in the non-secret lookup hint
_SECRET_BYTES = 32  # >=32 bytes of entropy in the secret half

# Sent by agents on the agent task API. auto_error=False so we can raise our own
# uniform 401 (matching the human-auth dependency's shape).
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

_CREDENTIALS_EXC = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate API key",
    headers={"WWW-Authenticate": "ApiKey"},
)


def _sha256(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class GeneratedKey:
    """The pieces of a freshly minted key: the raw secret (shown once), its
    stored hash, and the indexed prefix."""

    raw_key: str
    key_hash: str
    prefix: str


def generate_key() -> GeneratedKey:
    """Mint a new ``qf_<prefix>_<secret>`` key and the hash to persist.

    The prefix is hex (``0-9a-f`` only) so it can never contain the ``_``
    field delimiter — ``token_urlsafe`` would, which broke prefix parsing. The
    secret half stays high-entropy ``token_urlsafe``.
    """
    prefix = secrets.token_hex(_PREFIX_LEN // 2)  # 8 hex chars
    secret = secrets.token_urlsafe(_SECRET_BYTES)
    raw_key = f"{_KEY_PREFIX}_{prefix}_{secret}"
    return GeneratedKey(raw_key=raw_key, key_hash=_sha256(raw_key), prefix=prefix)


def _parse_prefix(raw_key: str) -> str | None:
    """Extract the lookup prefix from a raw key, or ``None`` if malformed.

    Expected shape ``qf_<prefix>_<secret>``: three+ ``_``-separated parts whose
    first part is the scheme tag.
    """
    parts = raw_key.split("_", 2)
    if len(parts) != 3 or parts[0] != _KEY_PREFIX or not parts[1] or not parts[2]:
        return None
    return parts[1]


async def issue_key(
    session: AsyncSession, *, agent: Member, scopes: list[str] | None = None
) -> tuple[ApiKey, str]:
    """Create and persist an ``ApiKey`` for ``agent``. Returns the row and the
    raw key (the only time the raw value exists in memory outside the client)."""
    generated = generate_key()
    api_key = ApiKey(
        agent_id=agent.id,
        key_hash=generated.key_hash,
        prefix=generated.prefix,
        scopes=scopes or [],
        is_active=True,
    )
    session.add(api_key)
    await session.flush()
    await session.refresh(api_key)
    return api_key, generated.raw_key


async def authenticate_key(session: AsyncSession, raw_key: str) -> Member | None:
    """Resolve a raw API key to its agent ``Member``, or ``None`` on any failure.

    Stamps ``last_used_at`` on success. The compare is constant-time so a wrong
    secret with a valid prefix can't be distinguished by timing.
    """
    prefix = _parse_prefix(raw_key)
    if prefix is None:
        return None

    api_key = (
        await session.execute(
            select(ApiKey).where(ApiKey.prefix == prefix, ApiKey.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if api_key is None:
        return None

    # Constant-time comparison of the stored vs computed hash.
    if not hmac.compare_digest(api_key.key_hash, _sha256(raw_key)):
        return None

    agent = (
        await session.execute(select(Member).where(Member.id == api_key.agent_id))
    ).scalar_one_or_none()
    if agent is None or not agent.is_active or agent.kind != "agent":
        return None

    api_key.last_used_at = datetime.now(UTC)
    await session.flush()
    return agent


async def get_current_agent(
    raw_key: Annotated[str | None, Depends(api_key_header)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Member:
    """FastAPI dependency: authenticate the ``X-API-Key`` header to an agent
    member (carrying ``workspace_id`` for scoping). 401 on any failure."""
    if not raw_key:
        raise _CREDENTIALS_EXC
    agent = await authenticate_key(session, raw_key)
    if agent is None:
        raise _CREDENTIALS_EXC
    return agent


CurrentAgent = Annotated[Member, Depends(get_current_agent)]
