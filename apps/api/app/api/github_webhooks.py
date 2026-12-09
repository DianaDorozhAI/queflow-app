"""Accept signed GitHub events for branches already linked to QueviFlow tasks."""

import hmac
import json
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, PositiveInt, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.models import Task, TaskGitHubBranch
from app.models.github import GitHubRuleDelivery
from app.services import github_license
from app.services.github_rule_deliveries import enabled

router = APIRouter(tags=["github"])
Session = Annotated[AsyncSession, Depends(get_session)]
Sha = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{40}$")]
Repo = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+$")]
Ref = Annotated[str, StringConstraints(min_length=1, max_length=255)]
MAX_PAYLOAD = 2 * 1024 * 1024


class Repository(BaseModel):
    full_name: Repo


class User(BaseModel):
    login: Annotated[str, StringConstraints(min_length=1, max_length=100)]


class Revision(BaseModel):
    sha: Sha
    ref: Ref
    repo: Repository | None


class PullRequest(BaseModel):
    head: Revision
    base: Revision
    user: User
    updated_at: AwareDatetime


class Event(BaseModel):
    number: PositiveInt
    repository: Repository
    pull_request: PullRequest


@router.post("/github/webhooks", status_code=202)
async def receive(request: Request, session: Session):
    if not enabled():
        raise HTTPException(404)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_PAYLOAD:
            raise HTTPException(413, "github_webhook_too_large")
    signature = request.headers.get("x-hub-signature-256", "")
    secret = settings.github_webhook_secret.get_secret_value().encode()
    expected = b"sha256=" + hmac.digest(secret, body, "sha256").hex().encode()
    if not hmac.compare_digest(signature.encode(), expected):
        raise HTTPException(403, "github_webhook_signature")
    if request.headers.get("x-github-event") != "pull_request":
        return Response(status_code=204)
    try:
        payload = json.loads(body)
        action = payload.get("action") if isinstance(payload, dict) else None
        if action not in ("opened", "synchronize", "reopened"):
            return Response(status_code=204)
        event = Event.model_validate(payload)
        delivery = UUID(request.headers.get("x-github-delivery", ""))
    except ValueError:
        raise HTTPException(422, "github_webhook_payload") from None

    pull = event.pull_request
    repo = event.repository.full_name
    scope = settings.github_webhook_repository
    if (
        (scope and repo.lower() != scope.lower()) or
        pull.head.repo is None or pull.head.repo.full_name.lower() != repo.lower() or
        pull.base.repo is None or pull.base.repo.full_name.lower() != repo.lower()
    ):
        return Response(status_code=204)
    linked_task = (await session.execute(
        select(TaskGitHubBranch, Task.workspace_id)
        .join(Task, Task.id == TaskGitHubBranch.task_id)
        .where(
            TaskGitHubBranch.repository == repo, TaskGitHubBranch.base == pull.base.ref,
            TaskGitHubBranch.branch == pull.head.ref, Task.is_deleted.is_(False),
        )
        .with_for_update(of=TaskGitHubBranch)
    )).one_or_none()
    if linked_task is None:
        return Response(status_code=204)
    branch, workspace_id = linked_task
    if branch.pull_number not in (None, event.number) or not await github_license.active(session, workspace_id):
        return Response(status_code=204)
    if await session.get(GitHubRuleDelivery, delivery):
        return Response(status_code=202)
    now = datetime.now(UTC)
    try:
        async with session.begin_nested():
            branch.pull_number = event.number
            branch.pull_author = pull.user.login
            session.add(GitHubRuleDelivery(
                id=delivery, branch_id=branch.id, action=action, head=pull.head.sha,
                base=pull.base.sha, event_at=pull.updated_at.astimezone(UTC),
                next_run_at=now, created_at=now,
            ))
            await session.flush()
    except IntegrityError:
        if not await session.get(GitHubRuleDelivery, delivery):
            raise
    return Response(status_code=202)
