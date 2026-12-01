"""Company endpoints: list, create, detail, patch, soft-delete (human JWT).

Workspace-scoped via ``get_current_member`` (404 for cross-workspace, like
tasks). Soft delete sets ``is_deleted`` and hides the row from list/detail.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Company, Member
from app.schemas.crm import CompanyCreate, CompanyOut, CompanyPatch
from app.services.auth import get_current_member
from app.services.crm import get_owned_company, reject_null_fields
from app.services.crm_import import ImportReport, import_crm_csv

router = APIRouter(prefix="/companies", tags=["companies"])


@router.post("/import", response_model=ImportReport)
async def import_companies(
    file: Annotated[UploadFile, File()],
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    preview: Annotated[bool, Query()] = True,
) -> ImportReport:
    return await import_crm_csv(session, current.workspace_id, file, "companies", preview=preview)


@router.get("", response_model=list[CompanyOut])
async def list_companies(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[CompanyOut]:
    rows = (
        (
            await session.execute(
                select(Company)
                .where(Company.workspace_id == current.workspace_id, Company.is_deleted.is_(False))
                .order_by(Company.name)
            )
        )
        .scalars()
        .all()
    )
    return [CompanyOut.model_validate(c) for c in rows]


@router.post("", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
async def create_company(
    body: CompanyCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CompanyOut:
    company = Company(
        workspace_id=current.workspace_id,
        name=body.name,
        domain=body.domain,
        notes=body.notes,
        is_deleted=False,
    )
    session.add(company)
    await session.flush()
    await session.refresh(company)
    return CompanyOut.model_validate(company)


@router.get("/{company_id}", response_model=CompanyOut)
async def get_company(
    company_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CompanyOut:
    company = await get_owned_company(session, company_id, current.workspace_id)
    return CompanyOut.model_validate(company)


@router.patch("/{company_id}", response_model=CompanyOut)
async def update_company(
    company_id: UUID,
    body: CompanyPatch,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CompanyOut:
    company = await get_owned_company(session, company_id, current.workspace_id)
    # Only apply keys the client actually sent (null clears, absent leaves).
    reject_null_fields(body, body.model_fields_set, ("name",))
    for key in body.model_fields_set:
        setattr(company, key, getattr(body, key))
    await session.flush()
    await session.refresh(company)
    return CompanyOut.model_validate(company)


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_company(
    company_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    company = await get_owned_company(session, company_id, current.workspace_id)
    company.is_deleted = True
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
