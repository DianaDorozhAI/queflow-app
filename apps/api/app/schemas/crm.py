"""CRM-light request/response schemas: company, contact, deal.

Wire contract (see ``docs/contracts/phase-4-crm.md``). Patch models use the
``model_fields_set`` pattern (the service applies only keys the client sent, so
``null`` clears a field and absent leaves it). ``deal.value`` is ``Numeric`` in
the DB but a plain float on the wire (display-only precision, MVP).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# --- Company -----------------------------------------------------------------


class CompanyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    domain: str | None = None
    notes: str | None = None


class CompanyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=500)
    domain: str | None = None
    notes: str | None = None


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    name: str
    domain: str | None = None
    notes: str | None = None
    is_deleted: bool
    created_at: datetime
    updated_at: datetime


# --- Contact -----------------------------------------------------------------


class ContactCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=500)
    company_id: UUID | None = None
    email: str | None = None
    phone: str | None = None
    title: str | None = None
    notes: str | None = None


class ContactPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=500)
    company_id: UUID | None = None
    email: str | None = None
    phone: str | None = None
    title: str | None = None
    notes: str | None = None


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    company_id: UUID | None = None
    display_name: str
    email: str | None = None
    phone: str | None = None
    title: str | None = None
    notes: str | None = None
    is_deleted: bool
    created_at: datetime
    updated_at: datetime


# --- Deal --------------------------------------------------------------------


class DealStageOut(BaseModel):
    id: str
    name: str | None = None


class DealStageRename(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class DealStageCreate(DealStageRename):
    after_stage: str | None = None


class DealCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    company_id: UUID | None = None
    contact_id: UUID | None = None
    stage: str | None = None
    value: float | None = None
    currency: str | None = None
    owner_id: UUID | None = None  # defaults to caller when omitted
    expected_close: date | None = None
    notes: str | None = None


class DealPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    company_id: UUID | None = None
    contact_id: UUID | None = None
    stage: str | None = None
    value: float | None = None
    currency: str | None = None
    owner_id: UUID | None = None
    expected_close: date | None = None
    notes: str | None = None
    board_order: int | None = None


class DealOut(BaseModel):
    """Full deal response. ``company_name`` is joined from the linked company
    (``None`` when no company) for pipeline cards — not stored on the deal row.
    ``value`` is serialized as a float (display-only precision, MVP)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    title: str
    company_id: UUID | None = None
    company_name: str | None = None
    contact_id: UUID | None = None
    stage: str
    value: float | None = None
    currency: str | None = None
    owner_id: UUID | None = None
    expected_close: date | None = None
    notes: str | None = None
    board_order: int
    is_deleted: bool
    created_at: datetime
    updated_at: datetime
