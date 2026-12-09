"""Auth request/response schemas: signup, login, token, current member."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupRequest(BaseModel):
    workspace_name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    display_name: str = Field(min_length=1, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class EmbedSsoRequest(BaseModel):
    """Trusted-host SSO: a host that already authenticated the user asks QueviFlow
    to provision/return a session for that identity (no password)."""

    workspace_name: str = Field(min_length=1, max_length=200)
    workspace_slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=200)


class MemberSummary(BaseModel):
    """Public-facing member shape used by the assignee picker and auth replies."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    display_name: str
    email: str | None = None


class WorkspaceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str


class TokenResponse(BaseModel):
    """Returned by login. ``token_type`` is always ``bearer``."""

    access_token: str
    token_type: str = "bearer"


class SignupResponse(TokenResponse):
    """Signup additionally echoes the created member + workspace."""

    member: MemberSummary
    workspace: WorkspaceSummary


class CurrentMember(BaseModel):
    """``GET /auth/me`` — the authenticated member plus its workspace id."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    display_name: str
    email: str | None = None
    workspace_id: UUID
