"""CRM-light domain logic: scoped getters (404), pipeline stage validation
(422), and same-workspace reference validation (company / contact / deal /
owner). Mirrors ``services/tasks.py``: 404 for missing/cross-workspace/deleted
rows (don't leak existence), 422 for bad input (invalid stage / unknown ref)."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Company, Contact, Deal, Member, Workspace
from app.models.crm import DEAL_STAGES
from app.schemas.crm import DealStageOut

# 422 by numeric literal — same rationale as services/tasks.py (the named
# Starlette constant was renamed/deprecated; the literal is warning-free).
_HTTP_422 = 422


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=_HTTP_422, detail=detail)


def _not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


# --- Scoped getters (non-deleted, workspace-scoped, else 404) ----------------


async def get_owned_company(
    session: AsyncSession, company_id: UUID, workspace_id: UUID
) -> Company:
    company = (
        await session.execute(
            select(Company).where(
                Company.id == company_id,
                Company.workspace_id == workspace_id,
                Company.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if company is None:
        raise _not_found("Company not found")
    return company


async def get_owned_contact(
    session: AsyncSession, contact_id: UUID, workspace_id: UUID
) -> Contact:
    contact = (
        await session.execute(
            select(Contact).where(
                Contact.id == contact_id,
                Contact.workspace_id == workspace_id,
                Contact.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if contact is None:
        raise _not_found("Contact not found")
    return contact


async def get_owned_deal(session: AsyncSession, deal_id: UUID, workspace_id: UUID) -> Deal:
    deal = (
        await session.execute(
            select(Deal).where(
                Deal.id == deal_id,
                Deal.workspace_id == workspace_id,
                Deal.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if deal is None:
        raise _not_found("Deal not found")
    return deal


# --- Validation --------------------------------------------------------------


async def crm_workspace(
    session: AsyncSession, workspace_id: UUID, *, lock: bool = False
) -> Workspace:
    workspace = await session.get(
        Workspace, workspace_id, with_for_update=lock, populate_existing=lock
    )
    if workspace is None:
        raise _not_found("Workspace not found")
    return workspace


def pipeline_stages(workspace: Workspace) -> list[DealStageOut]:
    if workspace.crm_stages is None:
        return [DealStageOut(id=key) for key in DEAL_STAGES]
    return [DealStageOut.model_validate(item) for item in workspace.crm_stages]


def validate_stage(stage: str, stages: list[DealStageOut]) -> None:
    keys = [item.id for item in stages]
    if stage not in keys:
        valid = ", ".join(keys)
        raise _unprocessable(f"Invalid stage '{stage}'; expected one of {valid}")


async def assert_company_in_workspace(
    session: AsyncSession, company_id: UUID, workspace_id: UUID
) -> None:
    """A referenced company must exist, be non-deleted, and be same-workspace.
    Raises 404 ("Company not found") otherwise — referencing a foreign/missing
    company is indistinguishable from it not existing (no existence leak)."""
    await get_owned_company(session, company_id, workspace_id)


async def assert_contact_in_workspace(
    session: AsyncSession, contact_id: UUID, workspace_id: UUID
) -> None:
    await get_owned_contact(session, contact_id, workspace_id)


async def assert_owner_in_workspace(
    session: AsyncSession, owner_id: UUID, workspace_id: UUID
) -> None:
    """The deal owner must be a member of the caller's workspace (422 if not)."""
    member = (
        await session.execute(
            select(Member).where(Member.id == owner_id, Member.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()
    if member is None:
        raise _unprocessable("owner_id is not a member of this workspace")


async def validate_deal_refs(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    company_id: UUID | None,
    contact_id: UUID | None,
    owner_id: UUID | None,
) -> None:
    """Validate any provided company / contact / owner references belong to the
    workspace. ``None`` values are skipped (the column stays/becomes null)."""
    if company_id is not None:
        await assert_company_in_workspace(session, company_id, workspace_id)
    if contact_id is not None:
        await assert_contact_in_workspace(session, contact_id, workspace_id)
    if owner_id is not None:
        await assert_owner_in_workspace(session, owner_id, workspace_id)


async def resolve_company_name(
    session: AsyncSession, company_id: UUID | None
) -> str | None:
    """The joined company name for ``DealOut.company_name`` (``None`` when the
    deal has no company, or the company was soft-deleted/detached)."""
    if company_id is None:
        return None
    name = (
        await session.execute(
            select(Company.name).where(
                Company.id == company_id,
                Company.is_deleted.is_(False),  # a soft-deleted company must not leak
            )
        )
    ).scalar_one_or_none()
    return name


def reject_null_fields(body, fields_set: set[str], non_nullable: tuple[str, ...]) -> None:
    """An explicit ``null`` for a NOT NULL column is a client error — surface it
    as a clean 422 instead of letting the flush die with an IntegrityError 500.
    Shared by the company/contact/deal PATCH routes."""
    for key in non_nullable:
        if key in fields_set and getattr(body, key) is None:
            raise _unprocessable(f"{key} cannot be null")


async def serialize_deal(session: AsyncSession, deal: Deal):
    """Build the ``DealOut`` wire shape, joining the company name for cards."""
    from app.schemas.crm import DealOut

    company_name = await resolve_company_name(session, deal.company_id)
    return DealOut(
        id=deal.id,
        workspace_id=deal.workspace_id,
        title=deal.title,
        company_id=deal.company_id,
        company_name=company_name,
        contact_id=deal.contact_id,
        stage=deal.stage,
        value=float(deal.value) if deal.value is not None else None,
        currency=deal.currency,
        owner_id=deal.owner_id,
        expected_close=deal.expected_close,
        notes=deal.notes,
        board_order=deal.board_order,
        is_deleted=deal.is_deleted,
        created_at=deal.created_at,
        updated_at=deal.updated_at,
    )
