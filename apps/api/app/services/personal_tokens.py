"""Durable personal access tokens (PATs) for human members.

A PAT authenticates to the SAME human REST API as a login JWT — but never
expires and carries no browser session — so an automation client (e.g. Claude)
can reach the full task/CRM API directly.

Raw format ``qfpat_<prefix>_<secret>`` — a distinct scheme tag from agent keys
(``qf_...``), so ``get_current_member`` can route a PAT to this verifier and the
two credential kinds can never be confused. Only the sha256 hash is stored; the
raw token is returned once at creation. Verification mirrors ``agent_keys``:
prefix lookup among active tokens → constant-time hash compare → resolve the
(active, human) member → stamp ``last_used_at``. Any failure returns ``None``.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Member, PersonalAccessToken

_SCHEME = "qfpat"
_PREFIX_LEN = 8  # chars in the non-secret lookup hint
_SECRET_BYTES = 32  # >=32 bytes of entropy in the secret half


def _sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class GeneratedToken:
    raw_token: str
    token_hash: str
    prefix: str


def generate_token() -> GeneratedToken:
    """Mint ``qfpat_<prefix>_<secret>`` and the hash to persist. The prefix is
    hex (no ``_``) so it can never collide with the field delimiter."""
    prefix = secrets.token_hex(_PREFIX_LEN // 2)  # 8 hex chars
    secret = secrets.token_urlsafe(_SECRET_BYTES)
    raw = f"{_SCHEME}_{prefix}_{secret}"
    return GeneratedToken(raw_token=raw, token_hash=_sha256(raw), prefix=prefix)


def looks_like_pat(raw: str) -> bool:
    """Cheap scheme check so the auth dependency can route a token to the PAT
    verifier (vs a login JWT) without a DB hit."""
    return raw.startswith(f"{_SCHEME}_")


def _parse_prefix(raw: str) -> str | None:
    parts = raw.split("_", 2)
    if len(parts) != 3 or parts[0] != _SCHEME or not parts[1] or not parts[2]:
        return None
    return parts[1]


async def issue_token(
    session: AsyncSession, *, member: Member, name: str | None = None
) -> tuple[PersonalAccessToken, str]:
    """Create and persist a PAT for ``member``. Returns the row and the raw
    token (the only time the raw value exists outside the client)."""
    generated = generate_token()
    pat = PersonalAccessToken(
        member_id=member.id,
        token_hash=generated.token_hash,
        prefix=generated.prefix,
        name=name,
        is_active=True,
    )
    session.add(pat)
    await session.flush()
    await session.refresh(pat)
    return pat, generated.raw_token


async def authenticate_token(session: AsyncSession, raw: str) -> Member | None:
    """Resolve a raw PAT to its (active, human) ``Member``, or ``None`` on any
    failure. Stamps ``last_used_at``; the hash compare is constant-time."""
    prefix = _parse_prefix(raw)
    if prefix is None:
        return None

    pat = (
        await session.execute(
            select(PersonalAccessToken).where(
                PersonalAccessToken.prefix == prefix,
                PersonalAccessToken.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if pat is None:
        return None

    if not hmac.compare_digest(pat.token_hash, _sha256(raw)):
        return None

    member = (
        await session.execute(select(Member).where(Member.id == pat.member_id))
    ).scalar_one_or_none()
    # PATs are human-only (an agent uses its qf_ key on the agent API instead).
    if member is None or not member.is_active or member.kind != "human":
        return None

    pat.last_used_at = datetime.now(UTC)
    await session.flush()
    return member
