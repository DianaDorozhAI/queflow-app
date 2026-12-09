"""Sign in with a verified GitHub identity independently of repository access."""

import hmac
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import _ensure_workspace_config
from app.api.github import ChallengeIn
from app.config import settings
from app.database import get_session
from app.models import GitHubIdentity, Member, Workspace
from app.schemas.auth import TokenResponse
from app.services import github
from app.services.security import create_access_token

router = APIRouter(prefix="/auth/github", tags=["auth"])
Session = Annotated[AsyncSession, Depends(get_session)]


class FinishIn(BaseModel):
    proof: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    action: Literal["sign_in", "create"]
    workspace_id: UUID | None = None


async def _members(session: AsyncSession, github_id: int):
    result = await session.execute(
        select(Member, Workspace)
        .join(GitHubIdentity, GitHubIdentity.member_id == Member.id)
        .join(Workspace, Workspace.id == Member.workspace_id)
        .where(
            GitHubIdentity.github_id == github_id,
            Member.kind == "human",
        )
        .order_by(Workspace.name, Workspace.id)
    )
    return result.all()


@router.get("")
async def status():
    return {"enabled": github.configured()}


@router.post("/device")
async def start():
    return await github.authorize(None)


@router.post("/device/poll")
async def poll(body: ChallengeIn, session: Session):
    authorization = await github.poll(None, body.challenge)
    if "access_token" not in authorization:
        return {"interval": authorization["interval"]}
    profile = await github.api(authorization["access_token"], "GET", "/user")
    profile_id = profile["id"]
    members = await _members(session, profile_id)
    proof = github.encrypt(json.dumps({
        "kind": "signin-proof",
        "github_id": profile_id,
        "name": (profile.get("name") or profile["login"])[:200],
    }))
    return {
        "proof": proof,
        "workspaces": [
            {"id": workspace.id, "name": workspace.name}
            for member, workspace in members if member.is_active
        ],
        "can_create": not members,
    }


@router.post("/complete", response_model=TokenResponse)
async def complete(body: FinishIn, session: Session):
    proof = json.loads(github.decrypt(body.proof, ttl=180))
    if proof.get("kind") != "signin-proof":
        raise HTTPException(409, "github_reconnect")
    profile_id = proof["github_id"]
    members = await _members(session, profile_id)
    if body.action == "sign_in":
        member = next((
            member for member, workspace in members
            if workspace.id == body.workspace_id and member.is_active
        ), None)
        if member is None:
            raise HTTPException(403, "github_workspace_unavailable")
    else:
        if members:
            raise HTTPException(409, "github_account_exists")
        # A stable, private namespace makes concurrent onboarding idempotent.
        key = settings.secret_key.encode()
        slug = "gh-" + hmac.digest(key, str(profile_id).encode(), "sha256").hex()[:32]
        workspace = Workspace(name=proof["name"], slug=slug)
        try:
            async with session.begin_nested():
                session.add(workspace)
                await session.flush()
                member = Member(workspace_id=workspace.id, kind="human", display_name=proof["name"])
                session.add(member)
                await session.flush()
                session.add(GitHubIdentity(member_id=member.id, github_id=profile_id))
                await _ensure_workspace_config(session, workspace.id, created=True)
        except IntegrityError:
            raise HTTPException(409, "github_account_exists") from None
    token = create_access_token(member_id=member.id, workspace_id=member.workspace_id)
    return TokenResponse(access_token=token)
