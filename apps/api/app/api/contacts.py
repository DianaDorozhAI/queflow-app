"""Contact endpoints: list (optionally by company), create, detail, patch,
soft-delete (human JWT). Workspace-scoped; a linked ``company_id`` must be a
non-deleted, same-workspace company (else 404 "Company not found")."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Contact, Member
from app.schemas.crm import ContactCreate, ContactOut, ContactPatch
from app.services.auth import get_current_member
from app.services.crm import (
    assert_company_in_workspace,
    get_owned_contact,
    reject_null_fields,
)
from app.services.crm_import import ImportReport, import_crm_csv

router = APIRouter(prefix="/contacts", tags=["contacts"])


@router.post("/import", response_model=ImportReport)
async def import_contacts(
    file: Annotated[UploadFile, File()],
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    preview: Annotated[bool, Query()] = True,
) -> ImportReport:
    return await import_crm_csv(session, current.workspace_id, file, "contacts", preview=preview)


@router.get("", response_model=list[ContactOut])
async def list_contacts(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
    company_id: Annotated[UUID | None, Query()] = None,
) -> list[ContactOut]:
    stmt = select(Contact).where(
        Contact.workspace_id == current.workspace_id, Contact.is_deleted.is_(False)
    )
    if company_id is not None:
        stmt = stmt.where(Contact.company_id == company_id)
    stmt = stmt.order_by(Contact.display_name)
    rows = (await session.execute(stmt)).scalars().all()
    return [ContactOut.model_validate(c) for c in rows]


@router.post("", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
async def create_contact(
    body: ContactCreate,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ContactOut:
    if body.company_id is not None:
        await assert_company_in_workspace(session, body.company_id, current.workspace_id)
    contact = Contact(
        workspace_id=current.workspace_id,
        company_id=body.company_id,
        display_name=body.display_name,
        email=body.email,
        phone=body.phone,
        title=body.title,
        notes=body.notes,
        is_deleted=False,
    )
    session.add(contact)
    await session.flush()
    await session.refresh(contact)
    return ContactOut.model_validate(contact)


@router.get("/{contact_id}", response_model=ContactOut)
async def get_contact(
    contact_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ContactOut:
    contact = await get_owned_contact(session, contact_id, current.workspace_id)
    return ContactOut.model_validate(contact)


@router.patch("/{contact_id}", response_model=ContactOut)
async def update_contact(
    contact_id: UUID,
    body: ContactPatch,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ContactOut:
    contact = await get_owned_contact(session, contact_id, current.workspace_id)
    fields_set = body.model_fields_set
    reject_null_fields(body, fields_set, ("display_name",))
    if "company_id" in fields_set and body.company_id is not None:
        await assert_company_in_workspace(session, body.company_id, current.workspace_id)
    for key in fields_set:
        setattr(contact, key, getattr(body, key))
    await session.flush()
    await session.refresh(contact)
    return ContactOut.model_validate(contact)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_contact(
    contact_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    contact = await get_owned_contact(session, contact_id, current.workspace_id)
    contact.is_deleted = True
    await session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
