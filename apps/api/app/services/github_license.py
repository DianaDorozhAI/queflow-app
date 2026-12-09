"""Validate Queflow-issued GitHub licenses locally without a billing service."""

from base64 import b64decode
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Workspace


class Claims(BaseModel):
    plan: Literal["queflow-github"]
    workspace_id: UUID
    email: str
    expires_at: AwareDatetime


def _decode(value: str) -> bytes:
    return b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def verify(token: str | None, workspace_id: UUID) -> Claims | None:
    public_key = settings.github_license_public_key
    if not token or len(token) > 4000 or not public_key:
        return None
    try:
        encoded, signature = token.split(".")
        payload = _decode(encoded)
        verifier = Ed25519PublicKey.from_public_bytes(_decode(public_key))
        verifier.verify(_decode(signature), payload)
        claims = Claims.model_validate_json(payload)
    except (ValueError, InvalidSignature, ValidationError):
        return None
    if claims.workspace_id != workspace_id or claims.expires_at <= datetime.now(UTC):
        return None
    return claims


async def active(session: AsyncSession, workspace_id: UUID) -> bool:
    workspace = await session.get(Workspace, workspace_id)
    return workspace is not None and verify(workspace.github_license, workspace_id) is not None


async def require(session: AsyncSession, workspace_id: UUID) -> None:
    if not await active(session, workspace_id):
        raise HTTPException(402, "github_license_required")
