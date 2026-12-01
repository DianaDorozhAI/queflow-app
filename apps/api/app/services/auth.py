"""Authentication dependency: resolve the bearer token to a Member.

The resolved ``Member`` carries ``workspace_id``; every router scopes its
queries to ``member.workspace_id`` so there is no cross-workspace leakage.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Member
from app.services import personal_tokens
from app.services.security import decode_access_token

# tokenUrl powers the Swagger "Authorize" button; auth is bearer-token based.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)

_CREDENTIALS_EXC = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_member(
    session: Annotated[AsyncSession, Depends(get_session)],
    x_auth_token: Annotated[str | None, Header(alias="X-Auth-Token")] = None,
    token: Annotated[str | None, Depends(oauth2_scheme)] = None,
) -> Member:
    # Prefer X-Auth-Token. Yandex Cloud Serverless Containers reject a request
    # carrying an `Authorization` header at the gateway (IAM) BEFORE it reaches
    # the app (403 "Forbidden: Not authorized"), so the browser sends the
    # session token in a custom header. `Authorization: Bearer` still works for
    # local dev, tests, and Swagger (no YC gateway there).
    tok = x_auth_token or token
    if not tok:
        raise _CREDENTIALS_EXC
    # Durable personal access token (``qfpat_...``) → full human-API, no expiry.
    # Routed by scheme tag so a login JWT never hits the PAT table and vice versa.
    if personal_tokens.looks_like_pat(tok):
        member = await personal_tokens.authenticate_token(session, tok)
        if member is None:
            raise _CREDENTIALS_EXC
        return member
    claims = decode_access_token(tok)
    if not claims:
        raise _CREDENTIALS_EXC
    sub = claims.get("sub")
    ws = claims.get("ws")
    if not sub or not ws:
        raise _CREDENTIALS_EXC
    try:
        member_id = UUID(sub)
        workspace_id = UUID(ws)
    except (ValueError, TypeError):
        raise _CREDENTIALS_EXC from None

    member = (
        await session.execute(select(Member).where(Member.id == member_id))
    ).scalar_one_or_none()
    # Token's workspace claim must match the member's actual workspace, and the
    # member must still be active.
    if member is None or member.workspace_id != workspace_id or not member.is_active:
        raise _CREDENTIALS_EXC
    return member


CurrentMember = Annotated[Member, Depends(get_current_member)]
