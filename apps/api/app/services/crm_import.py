"""CSV preview and import for the workspace's companies and contacts."""

import csv
import io
from collections import defaultdict
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Company, Contact
from app.services.crm import crm_workspace

ImportKind = Literal["companies", "contacts"]
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
COLUMN_NAMES = {
    "companies": {
        "name": ("name", "company", "company_name", "название", "компания", "название компании"),
        "domain": ("domain", "website", "домен", "сайт"),
        "notes": ("notes", "заметки", "примечания"),
    },
    "contacts": {
        "name": ("name", "display_name", "full name", "имя", "фио", "контакт"),
        "company": ("company", "company_name", "компания", "организация", "домен компании"),
        "email": ("email", "e-mail", "почта", "электронная почта"),
        "phone": ("phone", "телефон"),
        "title": ("title", "job title", "должность"),
        "notes": ("notes", "заметки", "примечания"),
    },
}


class ImportLine(BaseModel):
    line: int
    name: str
    company: str | None = None
    status: Literal["ready", "duplicate", "invalid"]
    reason: str | None = None


class ImportReport(BaseModel):
    rows: list[ImportLine]
    ready: int
    duplicates: int
    invalid: int


def _key(value: str | None) -> str:
    return " ".join((value or "").split()).casefold()


def _domain(value: str | None) -> str:
    return _key(value).removeprefix("https://").removeprefix("http://").removeprefix("www.").rstrip("/")


async def _read_rows(
    file: UploadFile, kind: ImportKind
) -> list[tuple[int, dict[str, str], bool]]:
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "csv_too_large")
    try:
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = data.decode("utf-16")
        else:
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1251")
    except UnicodeDecodeError:
        raise HTTPException(422, "csv_invalid") from None
    first = next((line for line in text.splitlines() if line.strip()), "")
    if not first or "\x00" in text:
        raise HTTPException(422, "csv_invalid")
    delimiter = max((",", ";", "\t"), key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    aliases = {
        alias: key for key, names in COLUMN_NAMES[kind].items() for alias in names
    }
    try:
        header = next(row for row in reader if any(cell.strip() for cell in row))
        keys = [aliases.get(_key(column)) for column in header]
        known = [key for key in keys if key is not None]
        if "name" not in known or len(set(known)) != len(known):
            raise HTTPException(422, "csv_headers")
        rows = []
        while True:
            line = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            if not any(cell.strip() for cell in row):
                continue
            if len(rows) == MAX_ROWS:
                raise HTTPException(422, "csv_too_many_rows")
            values = {
                key: cell.strip() for key, cell in zip(keys, row, strict=False) if key is not None
            }
            rows.append((line, values, any(cell.strip() for cell in row[len(header):])))
    except (csv.Error, StopIteration):
        raise HTTPException(422, "csv_invalid") from None
    if not rows:
        raise HTTPException(422, "csv_empty")
    return rows


async def import_crm_csv(
    session: AsyncSession,
    workspace_id: UUID,
    file: UploadFile,
    kind: ImportKind,
    *,
    preview: bool,
) -> ImportReport:
    data = await _read_rows(file, kind)
    if not preview:
        await crm_workspace(session, workspace_id, lock=True)
    companies = (await session.scalars(select(Company).where(
        Company.workspace_id == workspace_id, Company.is_deleted.is_(False)
    ))).all()
    company_index: dict[str, set[UUID]] = defaultdict(set)
    company_names = {_key(company.name) for company in companies}
    domain_names = {_domain(company.domain) for company in companies if _domain(company.domain)}
    for company in companies:
        company_index[_key(company.name)].add(company.id)
        if company.domain:
            company_index[_domain(company.domain)].add(company.id)

    emails: set[str] = set()
    contacts_by_name: set[tuple[str, UUID | None]] = set()
    if kind == "contacts":
        contacts = (await session.scalars(select(Contact).where(
            Contact.workspace_id == workspace_id, Contact.is_deleted.is_(False)
        ))).all()
        emails = {_key(item.email) for item in contacts if item.email}
        contacts_by_name = {(_key(item.display_name), item.company_id) for item in contacts}

    rows = []
    for line, values, extra_cells in data:
        name = values.get("name", "")
        company_ref = values.get("company") or None
        outcome = ImportLine(line=line, name=name[:500], company=company_ref, status="ready")
        rows.append(outcome)
        if not name or len(name) > 500 or extra_cells:
            outcome.status = "invalid"
            outcome.reason = "csv_column_count" if extra_cells else "csv_name_required"
            continue

        notes = values.get("notes") or None
        name_key = _key(name)
        if kind == "companies":
            domain = values.get("domain") or None
            domain_key = _domain(domain)
            if name_key in company_names or domain_key in domain_names:
                outcome.status = "duplicate"
                continue
            company_names.add(name_key)
            if domain_key:
                domain_names.add(domain_key)
            if not preview:
                session.add(
                    Company(workspace_id=workspace_id, name=name, domain=domain, notes=notes)
                )
            continue

        company_id = None
        if company_ref:
            matches = company_index[_key(company_ref)] | company_index[_domain(company_ref)]
            if len(matches) != 1:
                outcome.status = "invalid"
                outcome.reason = "csv_company_ambiguous" if matches else "csv_company_unknown"
                continue
            company_id = next(iter(matches))
        email = values.get("email") or None
        name_and_company = (name_key, company_id)
        email_key = _key(email)
        if email_key in emails or (not email_key and name_and_company in contacts_by_name):
            outcome.status = "duplicate"
            continue
        contacts_by_name.add(name_and_company)
        if email_key:
            emails.add(email_key)
        if not preview:
            session.add(Contact(
                workspace_id=workspace_id, company_id=company_id, display_name=name,
                email=email, phone=values.get("phone") or None,
                title=values.get("title") or None, notes=notes,
            ))
    if not preview:
        await session.flush()
    return ImportReport(
        rows=rows,
        ready=sum(item.status == "ready" for item in rows),
        duplicates=sum(item.status == "duplicate" for item in rows),
        invalid=sum(item.status == "invalid" for item in rows),
    )
