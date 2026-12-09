"""Auth endpoints: signup (creates workspace + admin + loads product config),
login, and the current-member lookup."""

from __future__ import annotations

import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.models import Member, Task, Workspace
from app.schemas.auth import (
    CurrentMember,
    EmbedSsoRequest,
    LoginRequest,
    MemberSummary,
    SignupRequest,
    SignupResponse,
    TokenResponse,
    WorkspaceSummary,
)
from app.services.auth import get_current_member
from app.services.config_loader import (
    ConfigError,
    load_config_file,
    load_config_into_workspace,
    workspace_matches_config,
)
from app.services.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


async def _ensure_workspace_config(
    session: AsyncSession, workspace_id: UUID, *, created: bool
) -> None:
    """(Re)seed the workspace's product structure from the deployment config when
    needed: on first create, when the workspace has no tasks, or when its
    persisted structure is STALE vs the current config (so config edits — new
    task types, renamed areas, the EN→RU switch — self-apply on the next
    login/embed). ``load_config_into_workspace`` renames the single existing
    product in place and never deletes it, so tasks survive a re-seed (only
    ``task.area_id`` is reset as areas are rebuilt). Idempotent: once the
    workspace matches the config it is left untouched."""
    try:
        config = load_config_file(settings.product_config)
    except ConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Product config could not be loaded: {exc}",
        ) from exc
    if created:
        await load_config_into_workspace(session, workspace_id, config)
        return
    task_count = (
        await session.scalar(
            select(func.count()).select_from(Task).where(Task.workspace_id == workspace_id)
        )
    ) or 0
    if task_count == 0 or not await workspace_matches_config(session, workspace_id, config):
        await load_config_into_workspace(session, workspace_id, config)


@router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    body: SignupRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> SignupResponse:
    # Slug must be globally unique (it scopes a tenant).
    existing_ws = (
        await session.execute(select(Workspace).where(Workspace.slug == body.slug))
    ).scalar_one_or_none()
    if existing_ws is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Workspace slug already taken"
        )

    workspace = Workspace(name=body.workspace_name, slug=body.slug)
    session.add(workspace)
    await session.flush()  # assign workspace.id

    member = Member(
        workspace_id=workspace.id,
        kind="human",
        display_name=body.display_name,
        email=str(body.email),
        password_hash=hash_password(body.password),
        is_active=True,
    )
    session.add(member)
    await session.flush()  # assign member.id

    # Seed the workspace's product structure from the configured YAML.
    await _ensure_workspace_config(session, workspace.id, created=True)

    token = create_access_token(member_id=member.id, workspace_id=workspace.id)
    return SignupResponse(
        access_token=token,
        token_type="bearer",
        member=MemberSummary.model_validate(member),
        workspace=WorkspaceSummary.model_validate(workspace),
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    # Email is unique per-workspace, so the same address may exist in several
    # workspaces. Match the candidate whose password verifies.
    candidates = (
        (
            await session.execute(
                select(Member).where(Member.email == str(body.email), Member.kind == "human")
            )
        )
        .scalars()
        .all()
    )
    member = next((m for m in candidates if verify_password(body.password, m.password_hash)), None)
    if member is None:
        # Same message for unknown-email and bad-password (no account enumeration).
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )
    if not member.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    # Self-heal: apply the current product config to this member's workspace when
    # stale, so a DIRECT QueviFlow login (not just the RIQ embed) also picks up the
    # RU structure / config changes.
    await _ensure_workspace_config(session, member.workspace_id, created=False)

    token = create_access_token(member_id=member.id, workspace_id=member.workspace_id)
    return TokenResponse(access_token=token, token_type="bearer")


@router.post("/embed-sso", response_model=TokenResponse)
async def embed_sso(
    body: EmbedSsoRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
    x_embed_secret: Annotated[str | None, Header()] = None,
) -> TokenResponse:
    """Trusted-host single sign-on. A host (e.g. RIQ) that has already
    authenticated the user calls this server-to-server with the shared
    ``QUEFLOW_EMBED_SECRET`` to obtain a QueviFlow session — find-or-create the
    workspace and an active, passwordless member for that identity. Designed so
    the host can drop the token into ``<iframe src=...?qf_token=>`` with no
    second login. NEVER call from the browser (it would leak the secret)."""
    secret = settings.embed_secret
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Embed SSO not configured"
        )
    # Constant-time compare so a wrong secret can't be timing-probed.
    if not x_embed_secret or not secrets.compare_digest(x_embed_secret, secret):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid embed secret")

    workspace = (
        await session.execute(select(Workspace).where(Workspace.slug == body.workspace_slug))
    ).scalar_one_or_none()
    created = workspace is None
    if created:
        workspace = Workspace(name=body.workspace_name, slug=body.workspace_slug)
        session.add(workspace)
        await session.flush()

    # (Re)seed product structure from config — on first create, when the
    # workspace has no tasks, or when its persisted structure is stale vs the
    # config (self-heals the EN "Acme Analytics" → RU "RIQ" switch and any later
    # config edit, without deleting tasks). See _ensure_workspace_config.
    await _ensure_workspace_config(session, workspace.id, created=created)

    member = (
        await session.execute(
            select(Member).where(
                Member.workspace_id == workspace.id,
                Member.email == str(body.email),
                Member.kind == "human",
            )
        )
    ).scalar_one_or_none()
    if member is None:
        member = Member(
            workspace_id=workspace.id,
            kind="human",
            display_name=body.display_name,
            email=str(body.email),
            password_hash=None,  # SSO-only identity; no password login path
            is_active=True,
        )
        session.add(member)
        await session.flush()
    elif not member.is_active:
        member.is_active = True  # heal a previously-disabled member

    token = create_access_token(member_id=member.id, workspace_id=workspace.id)
    return TokenResponse(access_token=token, token_type="bearer")


@router.get("/me", response_model=CurrentMember)
async def me(member: Annotated[Member, Depends(get_current_member)]) -> CurrentMember:
    return CurrentMember.model_validate(member)
