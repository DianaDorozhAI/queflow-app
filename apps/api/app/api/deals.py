"""Deal endpoints: list (filtered by stage / company), create, detail, patch
(incl. stage moves + board_order), soft-delete (human JWT).

Workspace-scoped (404 cross-workspace). A deal's stage must exist in the
workspace pipeline; ``owner_id`` defaults to the caller. Company /
contact / owner references must belong to the workspace. ``DealOut`` carries the
joined ``company_name`` for pipeline cards.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Deal, Member
from app.schemas.crm import (
    DealCreate,
    DealOut,
    DealPatch,
    DealStageCreate,
    DealStageOut,
    DealStageRename,
)
from app.services.auth import get_current_member
from app.services.crm import (
    crm_workspace,
    get_owned_deal,
    pipeline_stages,
    reject_null_fields,
    serialize_deal,
    validate_deal_refs,
    validate_stage,
)

router = APIRouter(prefix="/deals", tags=["deals"])
Human = Annotated[Member, Depends(get_current_member)]
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("/stages", response_model=list[DealStageOut])
async def list_stages(current: Human, session: Session) -> list[DealStageOut]:
    return pipeline_stages(await crm_workspace(session, current.workspace_id))


@router.post("/stages", response_model=list[DealStageOut], status_code=201)
async def add_stage(body: DealStageCreate, current: Human, session: Session) -> list[DealStageOut]:
    workspace = await crm_workspace(session, current.workspace_id, lock=True)
    stages = pipeline_stages(workspace)
    if len(stages) >= 24:
        raise HTTPException(422, "too_many_stages")
    at = len(stages)
    if body.after_stage is not None:
        validate_stage(body.after_stage, stages)
        at = next(index + 1 for index, item in enumerate(stages) if item.id == body.after_stage)
    stages.insert(at, DealStageOut(id=uuid4().hex, name=body.name))
    workspace.crm_stages = [stage.model_dump() for stage in stages]
    return stages


@router.patch("/stages/{stage_id}", response_model=list[DealStageOut])
async def rename_stage(
    stage_id: str, body: DealStageRename, current: Human, session: Session
) -> list[DealStageOut]:
    workspace = await crm_workspace(session, current.workspace_id, lock=True)
    stages = pipeline_stages(workspace)
    validate_stage(stage_id, stages)
    next(stage for stage in stages if stage.id == stage_id).name = body.name
    workspace.crm_stages = [stage.model_dump() for stage in stages]
    return stages


@router.delete("/stages/{stage_id}", response_model=list[DealStageOut])
async def remove_stage(
    stage_id: str,
    current: Human,
    session: Session,
    move_to: Annotated[str | None, Query()] = None,
) -> list[DealStageOut]:
    workspace = await crm_workspace(session, current.workspace_id, lock=True)
    stages = pipeline_stages(workspace)
    validate_stage(stage_id, stages)
    remaining = [stage for stage in stages if stage.id != stage_id]
    if not remaining:
        raise HTTPException(422, "last_stage")
    affected = (
        Deal.workspace_id == current.workspace_id,
        Deal.stage == stage_id,
        Deal.is_deleted.is_(False),
    )
    if move_to is not None:
        validate_stage(move_to, remaining)
        await session.execute(update(Deal).where(*affected).values(stage=move_to))
    elif await session.scalar(select(Deal.id).where(*affected).limit(1)) is not None:
        raise HTTPException(409, "stage_has_deals")
    workspace.crm_stages = [stage.model_dump() for stage in remaining]
    return remaining


@router.get("", response_model=list[DealOut])
async def list_deals(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    stage: Annotated[str | None, Query()] = None,
    company_id: Annotated[UUID | None, Query()] = None,
) -> list[DealOut]:
    stmt = select(Deal).where(
        Deal.workspace_id == current.workspace_id, Deal.is_deleted.is_(False)
    )
    if stage is not None:
        stmt = stmt.where(Deal.stage == stage)
    if company_id is not None:
        stmt = stmt.where(Deal.company_id == company_id)
    # Pipeline ordering: stage column, then within-column board order, then age.
    stmt = stmt.order_by(Deal.stage, Deal.board_order, Deal.created_at)
    rows = (await session.execute(stmt)).scalars().all()
    return [await serialize_deal(session, d) for d in rows]


@router.post("", response_model=DealOut, status_code=status.HTTP_201_CREATED)
async def create_deal(
    body: DealCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DealOut:
    workspace = await crm_workspace(session, current.workspace_id, lock=True)
    stages = pipeline_stages(workspace)
    stage = stages[0].id if body.stage is None else body.stage
    validate_stage(stage, stages)
    # Owner defaults to the creating member when omitted.
    owner_id = body.owner_id if body.owner_id is not None else current.id
    await validate_deal_refs(
        session,
        workspace_id=current.workspace_id,
        company_id=body.company_id,
        contact_id=body.contact_id,
        owner_id=owner_id,
    )

    deal = Deal(
        workspace_id=current.workspace_id,
        title=body.title,
        company_id=body.company_id,
        contact_id=body.contact_id,
        stage=stage,
        value=Decimal(str(body.value)) if body.value is not None else None,
        currency=body.currency,
        owner_id=owner_id,
        expected_close=body.expected_close,
        notes=body.notes,
        board_order=0,
        is_deleted=False,
    )
    session.add(deal)
    await session.flush()
    await session.refresh(deal)
    return await serialize_deal(session, deal)


@router.get("/{deal_id}", response_model=DealOut)
async def get_deal(
    deal_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DealOut:
    deal = await get_owned_deal(session, deal_id, current.workspace_id)
    return await serialize_deal(session, deal)


@router.patch("/{deal_id}", response_model=DealOut)
async def update_deal(
    deal_id: UUID,
    body: DealPatch,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DealOut:
    fields_set = body.model_fields_set
    reject_null_fields(body, fields_set, ("title", "stage", "board_order"))
    if body.stage is not None:
        workspace = await crm_workspace(session, current.workspace_id, lock=True)
        validate_stage(body.stage, pipeline_stages(workspace))
    deal = await get_owned_deal(session, deal_id, current.workspace_id)
    # Re-validate any reference the client is changing to a non-null value.
    await validate_deal_refs(
        session,
        workspace_id=current.workspace_id,
        company_id=body.company_id if "company_id" in fields_set else None,
        contact_id=body.contact_id if "contact_id" in fields_set else None,
        owner_id=body.owner_id if "owner_id" in fields_set else None,
    )

    for key in fields_set:
        value = getattr(body, key)
        # ``value`` is Numeric in the DB; coerce the wire float to Decimal.
        if key == "value" and value is not None:
            value = Decimal(str(value))
        setattr(deal, key, value)

    await session.flush()
    await session.refresh(deal)
    return await serialize_deal(session, deal)


@router.delete("/{deal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_deal(
    deal_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    deal = await get_owned_deal(session, deal_id, current.workspace_id)
    deal.is_deleted = True
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
