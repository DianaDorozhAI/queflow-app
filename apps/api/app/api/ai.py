"""Member-owned model setup and human review of managed task runs."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, SecretStr, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import AiAttempt, AiLaunchTemplate, ManagedAgent, Member, ModelConnection, Task
from app.services import ai_workflows, model_provider
from app.services.auth import get_current_member

router = APIRouter(prefix="/ai", tags=["managed-ai"])
Session = Annotated[AsyncSession, Depends(get_session)]
Human = Annotated[Member, Depends(get_current_member)]
ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ConnectionIn(BaseModel):
    api_key: SecretStr | None = None
    model: ModelName = model_provider.DEFAULT_MODEL
    provider: Literal["openai", "codex"] = "openai"


class ProfileIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    instructions: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)
    ]
    model: ModelName | None = None


class ProfileOut(ProfileIn):
    id: UUID


class SetupOut(BaseModel):
    available: bool
    connected: bool
    model: str
    provider: Literal["openai", "codex"]
    local_codex: bool
    profiles: list[ProfileOut]


class StartIn(BaseModel):
    worker_id: UUID
    reviewer_id: UUID | None = None


class LaunchTemplateIn(StartIn):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class LaunchTemplateOut(LaunchTemplateIn):
    id: UUID
    model_config = ConfigDict(from_attributes=True)


class DecisionIn(BaseModel):
    attempt_id: UUID
    decision: Literal["approve", "changes", "retry", "cancel"]
    feedback: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""


class AttemptOut(BaseModel):
    id: UUID
    number: int
    state: str
    created_at: datetime
    worker: str
    reviewer: str | None
    draft: str | None
    review: ai_workflows.ReviewResult | None
    feedback: str | None
    error: str | None
    model_config = ConfigDict(from_attributes=True)


class WorkflowOut(BaseModel):
    can_decide: bool
    attempts: list[AttemptOut]


def _require_human(member: Member) -> None:
    if member.kind != "human":
        raise HTTPException(403, "human_required")


async def _owned_profile(session: AsyncSession, member: Member, agent_id: UUID):
    row = (
        await session.execute(
            select(ManagedAgent, Member)
            .join(Member, Member.id == ManagedAgent.agent_id)
            .where(
                ManagedAgent.agent_id == agent_id,
                ManagedAgent.owner_id == member.id,
                Member.workspace_id == member.workspace_id,
                Member.is_active.is_(True),
            )
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "profile_not_found")
    return row


def _profile_out(profile: ManagedAgent, agent: Member) -> ProfileOut:
    return ProfileOut(
        id=profile.agent_id,
        name=agent.display_name,
        instructions=profile.instructions,
        model=profile.model,
    )


@router.get("/setup", response_model=SetupOut)
async def setup(current: Human, session: Session) -> SetupOut:
    _require_human(current)
    connection = await session.get(ModelConnection, current.id)
    try:
        model_provider.key_cipher()
        available = True
    except model_provider.ModelError:
        available = False
    profiles = (
        await session.execute(
            select(ManagedAgent, Member)
            .join(Member, Member.id == ManagedAgent.agent_id)
            .where(ManagedAgent.owner_id == current.id, Member.is_active.is_(True))
            .order_by(Member.display_name, Member.id)
        )
    ).all()
    return SetupOut(
        available=available,
        connected=connection is not None and available,
        model=connection.default_model if connection else model_provider.DEFAULT_MODEL,
        provider=connection.provider if connection else "openai",
        local_codex=model_provider.local_codex_available(),
        profiles=[_profile_out(profile, agent) for profile, agent in profiles],
    )


@router.put("/connection", response_model=SetupOut)
async def connect(body: ConnectionIn, current: Human, session: Session) -> SetupOut:
    _require_human(current)
    try:
        cipher = model_provider.key_cipher()
        existing = await session.get(ModelConnection, current.id)
        key = body.api_key.get_secret_value().strip() if body.api_key else ""
        if not key and (existing is None or existing.provider != body.provider):
            raise HTTPException(422, "key_required")
        if key and (len(key) > 512 or not key.isascii() or any(char.isspace() for char in key)):
            raise HTTPException(422, "connection_invalid")
        key = key or model_provider.decrypt_key(existing.encrypted_key)
        await model_provider.invoke(
            body.provider,
            key=key,
            model=body.model,
            instructions="Reply with OK only.",
            context="Connection check.",
            max_tokens=16,
        )
    except model_provider.ModelError as exc:
        raise HTTPException(
            503 if str(exc) == "encryption_unavailable" else 422, str(exc)
        ) from None

    # Serialize first-time saves for the same member. The network call already finished.
    await session.execute(select(Member.id).where(Member.id == current.id).with_for_update())
    existing = await session.get(ModelConnection, current.id, populate_existing=True)
    if existing is None:
        existing = ModelConnection(owner_id=current.id)
        session.add(existing)
    existing.encrypted_key = cipher.encrypt(key.encode()).decode()
    existing.default_model = body.model
    existing.provider = body.provider
    await session.flush()
    return await setup(current, session)


@router.post("/profiles", status_code=201, response_model=ProfileOut)
async def create_profile(body: ProfileIn, current: Human, session: Session) -> ProfileOut:
    _require_human(current)
    if await session.get(ModelConnection, current.id) is None:
        raise HTTPException(409, "connection_required")
    agent = Member(
        workspace_id=current.workspace_id, kind="agent", display_name=body.name, is_active=True
    )
    session.add(agent)
    await session.flush()
    profile = ManagedAgent(
        agent_id=agent.id, owner_id=current.id, instructions=body.instructions, model=body.model
    )
    session.add(profile)
    await session.flush()
    return _profile_out(profile, agent)


@router.put("/profiles/{agent_id}", response_model=ProfileOut)
async def edit_profile(
    agent_id: UUID, body: ProfileIn, current: Human, session: Session
) -> ProfileOut:
    _require_human(current)
    profile, agent = await _owned_profile(session, current, agent_id)
    agent.display_name, profile.instructions, profile.model = (
        body.name,
        body.instructions,
        body.model,
    )
    return _profile_out(profile, agent)


async def _owned_template(
    session: AsyncSession, member: Member, template_id: UUID
) -> AiLaunchTemplate:
    template = await session.scalar(
        select(AiLaunchTemplate)
        .where(AiLaunchTemplate.id == template_id, AiLaunchTemplate.owner_id == member.id)
        .with_for_update()
    )
    if template is None:
        raise HTTPException(404, "template_not_found")
    return template


async def _validate_template(
    body: LaunchTemplateIn, current: Member, session: AsyncSession
) -> None:
    if body.worker_id == body.reviewer_id:
        raise HTTPException(422, "distinct_agents_required")
    await _owned_profile(session, current, body.worker_id)
    if body.reviewer_id is not None:
        await _owned_profile(session, current, body.reviewer_id)


@router.get("/templates", response_model=list[LaunchTemplateOut])
async def list_templates(current: Human, session: Session) -> list[LaunchTemplateOut]:
    _require_human(current)
    templates = await session.scalars(
        select(AiLaunchTemplate)
        .where(AiLaunchTemplate.owner_id == current.id)
        .order_by(AiLaunchTemplate.name, AiLaunchTemplate.id)
    )
    return [LaunchTemplateOut.model_validate(template) for template in templates]


@router.post("/templates", status_code=201, response_model=LaunchTemplateOut)
async def create_template(
    body: LaunchTemplateIn, current: Human, session: Session
) -> LaunchTemplateOut:
    _require_human(current)
    await _validate_template(body, current, session)
    template = AiLaunchTemplate(owner_id=current.id, **body.model_dump())
    session.add(template)
    await session.flush()
    return LaunchTemplateOut.model_validate(template)


@router.put("/templates/{template_id}", response_model=LaunchTemplateOut)
async def edit_template(
    template_id: UUID, body: LaunchTemplateIn, current: Human, session: Session
) -> LaunchTemplateOut:
    _require_human(current)
    template = await _owned_template(session, current, template_id)
    await _validate_template(body, current, session)
    template.name = body.name
    template.worker_id = body.worker_id
    template.reviewer_id = body.reviewer_id
    return LaunchTemplateOut.model_validate(template)


@router.delete("/templates/{template_id}", status_code=204)
async def delete_template(template_id: UUID, current: Human, session: Session) -> Response:
    _require_human(current)
    template = await _owned_template(session, current, template_id)
    await session.delete(template)
    return Response(status_code=204)


async def _task(session: AsyncSession, current: Member, task_id: UUID, lock=False) -> Task:
    _require_human(current)
    stmt = select(Task).where(
        Task.id == task_id, Task.workspace_id == current.workspace_id, Task.is_deleted.is_(False)
    )
    task = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if task is None:
        raise HTTPException(404, "task_not_found")
    return task


def _attempt_out(attempt: AiAttempt) -> AttemptOut:
    return AttemptOut.model_validate(
        {
            **{
                field: getattr(attempt, field)
                for field in (
                    "id",
                    "number",
                    "state",
                    "created_at",
                    "draft",
                    "review",
                    "feedback",
                    "error",
                )
            },
            "worker": attempt.snapshot["work"]["name"],
            "reviewer": attempt.snapshot.get("review", {}).get("name"),
        }
    )


async def _workflow(session: AsyncSession, current: Member, task_id: UUID) -> WorkflowOut:
    attempts = (
        (
            await session.execute(
                select(AiAttempt)
                .where(AiAttempt.task_id == task_id)
                .order_by(AiAttempt.number.desc())
            )
        )
        .scalars()
        .all()
    )
    return WorkflowOut(
        can_decide=bool(attempts and attempts[0].owner_id == current.id),
        attempts=[_attempt_out(attempt) for attempt in attempts],
    )


@router.get("/tasks/{task_id}", response_model=WorkflowOut)
async def workflow(task_id: UUID, current: Human, session: Session) -> WorkflowOut:
    await _task(session, current, task_id)
    return await _workflow(session, current, task_id)


@router.post("/tasks/{task_id}/start", response_model=WorkflowOut, status_code=201)
async def start(task_id: UUID, body: StartIn, current: Human, session: Session) -> WorkflowOut:
    task = await _task(session, current, task_id, lock=True)
    latest = await ai_workflows.latest_attempt(session, task_id)
    if latest and latest.state in ai_workflows.ACTIVE_STATES:
        raise HTTPException(409, "workflow_active")
    if task.assignee_id is not None:
        assignee = await session.get(Member, task.assignee_id)
        if (
            assignee
            and assignee.kind == "agent"
            and not await session.get(ManagedAgent, assignee.id)
        ):
            raise HTTPException(409, "external_agent_assigned")
    if body.worker_id == body.reviewer_id:
        raise HTTPException(422, "distinct_agents_required")
    connection = await session.get(ModelConnection, current.id)
    if connection is None:
        raise HTTPException(409, "connection_required")
    try:
        model_provider.decrypt_key(connection.encrypted_key)
    except model_provider.ModelError as exc:
        raise HTTPException(409, str(exc)) from None
    snapshot = {
        "input": {
            "title": task.title,
            "description": (task.description or "")[:12000],
            "fields": {
                key: str(value)[:1000] for key, value in list(task.custom_fields.items())[:25]
            },
        },
        "initial_status": task.status,
        "provider": connection.provider,
    }
    profiles = {"work": body.worker_id}
    if body.reviewer_id is not None:
        profiles["review"] = body.reviewer_id
    for stage, key in profiles.items():
        profile, agent = await _owned_profile(session, current, key)
        snapshot[stage] = {
            "id": str(key),
            "name": agent.display_name,
            "instructions": profile.instructions,
            "model": profile.model or connection.default_model,
        }
    session.add(
        AiAttempt(
            task_id=task_id,
            owner_id=current.id,
            number=latest.number + 1 if latest else 1,
            state="queued_work",
            snapshot=snapshot,
        )
    )
    await ai_workflows.set_board_status(session, task, "in_progress", current.id)
    await session.flush()
    return await _workflow(session, current, task_id)


@router.post("/tasks/{task_id}/decision", response_model=WorkflowOut)
async def decide(task_id: UUID, body: DecisionIn, current: Human, session: Session) -> WorkflowOut:
    task = await _task(session, current, task_id, lock=True)
    latest = await ai_workflows.latest_attempt(session, task_id)
    if latest is None or latest.id != body.attempt_id:
        raise HTTPException(409, "attempt_changed")
    if latest.owner_id != current.id:
        raise HTTPException(403, "decision_owner_required")
    if body.decision == "cancel" and latest.state in (*ai_workflows.ACTIVE_STATES, "failed"):
        latest.state = "cancelled"
        latest.lease_until = None
        await ai_workflows.set_board_status(
            session, task, latest.snapshot["initial_status"], current.id
        )
    elif body.decision == "approve" and latest.state == "approval":
        latest.state = "approved"
        await ai_workflows.set_board_status(session, task, "done", current.id)
    elif (body.decision, latest.state) in (("changes", "approval"), ("retry", "failed")):
        if body.decision == "changes" and not body.feedback:
            raise HTTPException(422, "feedback_required")
        snapshot = latest.snapshot
        if body.decision == "changes":
            latest.state, latest.feedback = "rework", body.feedback
            previous = snapshot["input"]
            snapshot = {
                **snapshot,
                "input": {
                    **previous,
                    "feedback": body.feedback,
                    "previous_draft": latest.draft,
                    "previous_review": latest.review,
                },
            }
        draft = latest.draft if body.decision == "retry" and "review" in snapshot else None
        session.add(
            AiAttempt(
                task_id=task_id,
                owner_id=current.id,
                number=latest.number + 1,
                snapshot=snapshot,
                draft=draft,
                state="queued_review" if draft else "queued_work",
            )
        )
        await ai_workflows.set_board_status(session, task, "in_progress", current.id)
    else:
        raise HTTPException(409, "attempt_changed")
    await session.flush()
    return await _workflow(session, current, task_id)
