"""Project-wide document storage and source metadata."""

import logging
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.project_rules import CurrentMember, RuleOut, RuleText, Session
from app.models import ContextDocument, Member, ProjectRule
from app.services import attachments, storage
from app.services.tasks import get_product_for_workspace

router = APIRouter(prefix="/products/{product_id}/context-documents", tags=["project-context"])
log = logging.getLogger(__name__)
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=36)]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    filename: str
    mime: str
    size_bytes: int
    tags: list[str]
    use_for_ai: bool
    created_at: datetime


class DocumentPatch(BaseModel):
    tags: Annotated[list[Tag], Field(max_length=8)] | None = None
    use_for_ai: bool | None = None


class DocumentRuleIn(BaseModel):
    text: RuleText


async def _check_project(product_id: UUID, current: Member, session: AsyncSession) -> None:
    if current.kind != "human":
        raise HTTPException(403, "human_required")
    await get_product_for_workspace(session, product_id, current.workspace_id)


async def _find(product_id: UUID, document_id: UUID, current: Member, session: AsyncSession) -> ContextDocument:
    await _check_project(product_id, current, session)
    document = await session.scalar(select(ContextDocument).where(
        ContextDocument.id == document_id, ContextDocument.product_id == product_id,
    ))
    if document is None:
        raise HTTPException(404, "context_document_unavailable")
    return document


@router.get("", response_model=list[DocumentOut])
async def list_documents(product_id: UUID, current: CurrentMember, session: Session):
    await _check_project(product_id, current, session)
    return (await session.scalars(
        select(ContextDocument).where(ContextDocument.product_id == product_id)
        .order_by(ContextDocument.created_at.desc(), ContextDocument.id)
    )).all()


@router.post("", response_model=DocumentOut, status_code=201)
async def upload(product_id: UUID, current: CurrentMember, session: Session,
                 file: Annotated[UploadFile, File()]):
    await _check_project(product_id, current, session)
    data = await file.read(attachments.max_bytes() + 1)
    filename, mime = attachments.validate_upload(file.filename, file.content_type, data)
    document_id = uuid4()
    key = storage.storage_key(current.workspace_id, document_id, filename)
    await storage.save_bytes(key, data)
    document = ContextDocument(
        id=document_id, product_id=product_id, filename=filename, mime=mime,
        size_bytes=len(data), file_url=key, tags=[], use_for_ai=False,
    )
    session.add(document)
    await session.flush()
    await session.refresh(document)
    return document


@router.get("/{document_id}/download")
async def download(product_id: UUID, document_id: UUID, current: CurrentMember, session: Session):
    document = await _find(product_id, document_id, current, session)
    return await attachments.download_response(document)


@router.patch("/{document_id}", response_model=DocumentOut)
async def patch(product_id: UUID, document_id: UUID, body: DocumentPatch,
                current: CurrentMember, session: Session):
    document = await _find(product_id, document_id, current, session)
    if body.use_for_ai is not None:
        if body.use_for_ai and document.mime not in attachments.TEXT_MIMES:
            raise HTTPException(422, "context_document_unsupported")
        document.use_for_ai = body.use_for_ai
    if body.tags is not None:
        seen = set()
        document.tags = []
        for tag in body.tags:
            if tag.casefold() not in seen:
                document.tags.append(tag)
                seen.add(tag.casefold())
    await session.flush()
    return document


@router.delete("/{document_id}", status_code=204)
async def delete_document(product_id: UUID, document_id: UUID, current: CurrentMember, session: Session):
    document = await _find(product_id, document_id, current, session)
    key = document.file_url
    await session.execute(
        update(ProjectRule).where(ProjectRule.source_document_id == document.id)
        .values(source_document_id=None)
    )
    await session.delete(document)
    await session.commit()
    try:
        await storage.delete_bytes(key)
    except (OSError, storage.StorageError):
        log.warning("Could not remove the stored blob for context document %s", document_id, exc_info=True)


@router.post("/{document_id}/rules", response_model=RuleOut, status_code=201)
async def create_rule(product_id: UUID, document_id: UUID, body: DocumentRuleIn,
                      current: CurrentMember, session: Session):
    await _find(product_id, document_id, current, session)
    rule = ProjectRule(product_id=product_id, source_document_id=document_id,
                       created_by_id=current.id, text=body.text)
    session.add(rule)
    await session.flush()
    return RuleOut.model_validate(rule).model_copy(update={"created_by_name": current.display_name})
