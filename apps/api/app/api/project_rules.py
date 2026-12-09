"""Reuse decisions recorded in tasks within the same project."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints
from sqlalchemy import String, and_, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Attachment, Member, Product, ProjectRule, Task, TaskRuleLink
from app.schemas.attachment import AttachmentOut
from app.services.auth import get_current_member
from app.services.report_rule_check import ReportTimezoneCheck
from app.services.task_events import record_event
from app.services.tasks import get_product_for_workspace

router = APIRouter(tags=["project-rules"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentMember = Annotated[Member, Depends(get_current_member)]
RuleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
TASK_RULE_LIMIT = 8


class RuleSourceIn(BaseModel):
    source_url: HttpUrl | None = None
    source_attachment_id: UUID | None = None


class RuleIn(RuleSourceIn):
    text: RuleText
    check: ReportTimezoneCheck | None = None


class RuleBatchIn(RuleSourceIn):
    texts: list[RuleText] = Field(min_length=1, max_length=40)


class RuleStateIn(BaseModel):
    is_archived: bool


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    text: str
    source_url: str | None
    source_task_id: UUID | None
    source_attachment_id: UUID | None
    source_document_id: UUID | None
    source_task_title: str | None = None
    created_by_name: str | None = None
    is_archived: bool
    check: ReportTimezoneCheck | None = None


class ContextAttachmentOut(AttachmentOut):
    task_id: UUID
    task_title: str


class RuleTaskMatch(BaseModel):
    id: UUID
    title: str
    linked: bool


def _check_human(member: Member) -> None:
    if member.kind != "human":
        raise HTTPException(403, "human_required")


def _rules_with_sources(product_id: UUID):
    return (
        select(ProjectRule, Task.title, Member.display_name)
        .outerjoin(Task, (Task.id == ProjectRule.source_task_id) & Task.is_deleted.is_(False))
        .outerjoin(Member, Member.id == ProjectRule.created_by_id)
        .where(ProjectRule.product_id == product_id)
    )


def _output(rule: ProjectRule, task_title: str | None, author: str | None) -> RuleOut:
    return RuleOut.model_validate(rule).model_copy(
        update={"source_task_title": task_title, "created_by_name": author}
    )


@router.get("/products/{product_id}/rules", response_model=list[RuleOut])
async def list_rules(product_id: UUID, current: CurrentMember, session: Session) -> list[RuleOut]:
    _check_human(current)
    await get_product_for_workspace(session, product_id, current.workspace_id)
    rows = await session.execute(
        _rules_with_sources(product_id)
        .order_by(ProjectRule.is_archived, ProjectRule.created_at.desc(), ProjectRule.id)
    )
    return [_output(rule, title, author) for rule, title, author in rows]


async def _source_task(
    task_id: UUID, current: Member, session: AsyncSession, *, lock: bool = False,
) -> Task:
    _check_human(current)
    query = select(Task).where(
        Task.id == task_id, Task.workspace_id == current.workspace_id, Task.is_deleted.is_(False),
    )
    task = await session.scalar(query.with_for_update() if lock else query)
    if task is None:
        raise HTTPException(404, "task_not_found")
    return task


async def _validate_source(
    session: AsyncSession, task: Task, source: RuleSourceIn,
) -> None:
    if source.source_attachment_id and await session.scalar(
        select(Attachment.id).where(
            Attachment.id == source.source_attachment_id, Attachment.task_id == task.id,
        )
    ) is None:
        raise HTTPException(422, "project_rule_attachment_unavailable")


def _new_rule(task: Task, member: Member, body: RuleIn) -> ProjectRule:
    return ProjectRule(
        product_id=task.product_id,
        source_task_id=task.id,
        created_by_id=member.id,
        text=body.text,
        source_url=str(body.source_url) if body.source_url else None,
        source_attachment_id=body.source_attachment_id,
        check=body.check.model_dump(mode="json") if body.check else None,
    )


async def _record_creation(session: AsyncSession, task: Task, member: Member) -> None:
    await record_event(
        session, workspace_id=task.workspace_id, task_id=task.id,
        actor_id=member.id, kind="project_rule_created",
    )


@router.post("/tasks/{task_id}/project-rules", response_model=RuleOut, status_code=201)
async def create_rule(
    task_id: UUID, body: RuleIn, current: CurrentMember, session: Session
) -> RuleOut:
    task = await _source_task(task_id, current, session)
    await _validate_source(session, task, body)
    rule = _new_rule(task, current, body)
    session.add(rule)
    await session.flush()
    await _record_creation(session, task, current)
    return _output(rule, task.title, current.display_name)


@router.post("/tasks/{task_id}/project-rules/import", response_model=list[RuleOut], status_code=201)
async def import_rules(
    task_id: UUID, body: RuleBatchIn, current: CurrentMember, session: Session
) -> list[RuleOut]:
    task = await _source_task(task_id, current, session)
    await _validate_source(session, task, body)
    await session.get(Product, task.product_id, with_for_update=True)
    source = str(body.source_url) if body.source_url else None
    existing = set(await session.scalars(
        select(ProjectRule.text).where(
            ProjectRule.product_id == task.product_id, ProjectRule.source_url == source,
            ProjectRule.source_attachment_id == body.source_attachment_id,
            ProjectRule.is_archived.is_(False),
        )
    ))
    rules = [
        _new_rule(task, current, RuleIn(text=text, source_url=body.source_url,
                                        source_attachment_id=body.source_attachment_id))
        for text in dict.fromkeys(body.texts) if text not in existing
    ]
    if rules:
        session.add_all(rules)
        await session.flush()
        await _record_creation(session, task, current)
    return [_output(rule, task.title, current.display_name) for rule in rules]


@router.get("/products/{product_id}/context-attachments", response_model=list[ContextAttachmentOut])
async def context_attachments(product_id: UUID, current: CurrentMember, session: Session):
    _check_human(current)
    await get_product_for_workspace(session, product_id, current.workspace_id)
    rows = await session.execute(
        select(Attachment, Task.title).join(Task, Attachment.task_id == Task.id)
        .where(Task.product_id == product_id, Task.workspace_id == current.workspace_id,
               Task.is_deleted.is_(False))
        .order_by(Attachment.created_at.desc(), Attachment.id)
    )
    return [
        ContextAttachmentOut(**AttachmentOut.model_validate(attachment).model_dump(), task_title=title)
        for attachment, title in rows
    ]


async def active_task_rule_ids(session: AsyncSession, task: Task) -> list[UUID]:
    return list(await session.scalars(
        select(TaskRuleLink.rule_id).join(ProjectRule, ProjectRule.id == TaskRuleLink.rule_id)
        .where(TaskRuleLink.task_id == task.id, ProjectRule.product_id == task.product_id,
               ProjectRule.is_archived.is_(False))
        .order_by(TaskRuleLink.rule_id)
    ))


@router.get("/tasks/{task_id}/linked-project-rules", response_model=list[UUID])
async def list_task_rules(task_id: UUID, current: CurrentMember, session: Session):
    task = await _source_task(task_id, current, session)
    return await active_task_rule_ids(session, task)


@router.get("/products/{product_id}/rules/{rule_id}/tasks", response_model=list[RuleTaskMatch])
async def search_rule_tasks(product_id: UUID, rule_id: UUID, current: CurrentMember, session: Session,
                            q: Annotated[str, Query(max_length=120)] = ""):
    _check_human(current)
    await get_product_for_workspace(session, product_id, current.workspace_id)
    rule = await session.get(ProjectRule, rule_id)
    if rule is None or rule.product_id != product_id or rule.is_archived:
        raise HTTPException(404, "project_rule_unavailable")
    term = q.strip()
    title = func.queflow_casefold(Task.title) if session.get_bind().dialect.name == "sqlite" else func.lower(Task.title)
    task_id = func.replace(cast(Task.id, String), "-", "")
    id_prefix = term.removeprefix("#").replace("-", "").lower()
    match_title = title.contains(term.casefold(), autoescape=True)
    linked = TaskRuleLink.task_id.is_not(None)
    if not term:
        match = linked
    elif id_prefix and all(char in "0123456789abcdef" for char in id_prefix):
        match = or_(match_title, task_id.startswith(id_prefix))
    else:
        match = match_title
    rows = await session.execute(
        select(Task.id, Task.title, linked)
        .outerjoin(TaskRuleLink, and_(TaskRuleLink.task_id == Task.id, TaskRuleLink.rule_id == rule_id))
        .where(Task.product_id == product_id, Task.workspace_id == current.workspace_id,
               Task.type_key != "process", Task.is_deleted.is_(False), match)
        .order_by(linked.desc(), Task.title, Task.id).limit(12)
    )
    return [RuleTaskMatch(id=id, title=task_title, linked=linked) for id, task_title, linked in rows]


@router.put("/tasks/{task_id}/linked-project-rules/{rule_id}", status_code=204)
async def link_task_rule(task_id: UUID, rule_id: UUID, current: CurrentMember, session: Session):
    task = await _source_task(task_id, current, session, lock=True)
    rule = await session.scalar(select(ProjectRule).where(
        ProjectRule.id == rule_id, ProjectRule.product_id == task.product_id,
        ProjectRule.is_archived.is_(False),
    ).with_for_update())
    if rule is None:
        raise HTTPException(404, "project_rule_unavailable")
    existing = await session.get(TaskRuleLink, (task.id, rule.id))
    if existing is None:
        all_links = await session.scalars(select(TaskRuleLink.rule_id).where(TaskRuleLink.task_id == task.id))
        if len(all_links.all()) >= TASK_RULE_LIMIT:
            raise HTTPException(409, "project_rule_limit")
        session.add(TaskRuleLink(task_id=task.id, rule_id=rule.id))


@router.delete("/tasks/{task_id}/linked-project-rules/{rule_id}", status_code=204)
async def unlink_task_rule(task_id: UUID, rule_id: UUID, current: CurrentMember, session: Session):
    task = await _source_task(task_id, current, session, lock=True)
    link = await session.get(TaskRuleLink, (task.id, rule_id))
    if link:
        await session.delete(link)


@router.patch("/products/{product_id}/rules/{rule_id}", response_model=RuleOut)
async def set_rule_state(
    product_id: UUID, rule_id: UUID, body: RuleStateIn, current: CurrentMember, session: Session
) -> RuleOut:
    _check_human(current)
    await get_product_for_workspace(session, product_id, current.workspace_id)
    result = await session.execute(
        _rules_with_sources(product_id).where(ProjectRule.id == rule_id).with_for_update(of=ProjectRule)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(404, "project_rule_unavailable")
    rule, title, author = row
    rule.is_archived = body.is_archived
    if rule.is_archived:
        await session.execute(delete(TaskRuleLink).where(TaskRuleLink.rule_id == rule.id))
    await session.flush()
    return _output(rule, title, author)
