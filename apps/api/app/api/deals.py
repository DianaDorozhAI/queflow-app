"""Deal endpoints: list (filtered by stage / company), create, detail, patch
(incl. stage moves + board_order), soft-delete (human JWT).

Workspace-scoped (404 cross-workspace). ``stage`` is validated against
``DEAL_STAGES`` (422 otherwise); ``owner_id`` defaults to the caller. Company /
contact / owner references must belong to the workspace. ``DealOut`` carries the
joined ``company_name`` for pipeline cards.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Deal, Member
from app.schemas.crm import DealCreate, DealOut, DealPatch
from app.services.auth import get_current_member
from app.services.crm import (
    get_owned_deal,
    reject_null_fields,
    serialize_deal,
    validate_deal_refs,
    validate_stage,
)

router = APIRouter(prefix="/deals", tags=["deals"])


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
    validate_stage(body.stage)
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
        stage=body.stage,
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
    deal = await get_owned_deal(session, deal_id, current.workspace_id)
    fields_set = body.model_fields_set

    reject_null_fields(body, fields_set, ("title", "stage", "board_order"))
    if "stage" in fields_set:
        validate_stage(body.stage)  # non-None guaranteed by reject_null_fields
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
