"""Verify the supported daily-report contract without executing repository code."""

import base64
import binascii
import json
import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project_rule import ProjectRule
from app.services import github

MAX_MANIFEST_BYTES = 16_384
COMPARE_FILE_LIMIT = 300


class ReportTimezoneCheck(BaseModel):
    kind: Literal["report_timezone"]
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    timezone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]

    @field_validator("path")
    @classmethod
    def relative_json_path(cls, value: str) -> str:
        if (
            not value.endswith(".json")
            or any(part in ("", ".", "..") for part in value.split("/"))
            or "\\" in value
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
        ):
            raise ValueError("A repository-relative JSON path is required")
        return value

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("An IANA time zone is required") from None
        return value


class RuleSnapshot(BaseModel):
    id: UUID
    text: str
    source_task_id: UUID | None
    source_url: str | None
    check: ReportTimezoneCheck


class ReportEvidence(BaseModel):
    rule: RuleSnapshot
    status: Literal["passed", "failed", "unverified"]
    line: int | None = None
    occurred_at_utc: datetime | None = None
    restaurant_time: datetime | None = None
    expected_date: str | None = None
    actual_date: str | None = None


class BranchRuleReview(BaseModel):
    status: Literal["passed", "failed", "not_applicable", "unverified"]
    head: str
    author: str | None
    checked_at: datetime
    findings: list[ReportEvidence]


async def project_rules(session: AsyncSession, product_id: UUID) -> list[RuleSnapshot]:
    active = await session.scalars(
        select(ProjectRule).where(
            ProjectRule.product_id == product_id, ProjectRule.is_archived.is_(False),
            ProjectRule.check.is_not(None),
        ).order_by(ProjectRule.created_at, ProjectRule.id)
    )
    return [
        RuleSnapshot.model_validate(rule, from_attributes=True) for rule in active
    ]


def _report_evidence(rule: RuleSnapshot, blob: dict) -> ReportEvidence:
    fallback = ReportEvidence(rule=rule, status="unverified")
    if (
        blob.get("type") != "file"
        or blob.get("encoding") != "base64"
        or blob.get("size", MAX_MANIFEST_BYTES + 1) > MAX_MANIFEST_BYTES
    ):
        return fallback
    try:
        encoded = "".join(blob["content"].split())
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_MANIFEST_BYTES:
            return fallback
        source = raw.decode("utf-8")
        policy = json.loads(source)["day_timezone"]
    except (binascii.Error, ValueError, TypeError, KeyError):
        return fallback
    occurrences = list(re.finditer(r'"day_timezone"\s*:', source))
    if len(occurrences) != 1 or policy not in ("utc", "restaurant_local"):
        return fallback

    zone = ZoneInfo(rule.check.timezone)
    samples = (
        datetime(2026, 12, 9, 0, 30, tzinfo=zone),
        datetime(2026, 12, 9, 23, 30, tzinfo=zone),
        datetime(2026, 12, 9, 0, 1, tzinfo=zone),
        datetime(2026, 12, 9, 23, 59, tzinfo=zone),
    )
    event = next(
        (sample for sample in samples if sample.date() != sample.astimezone(UTC).date()), None
    )
    if event is None:
        return fallback
    expected = event.date()
    actual = expected if policy == "restaurant_local" else event.astimezone(UTC).date()
    return ReportEvidence(
        rule=rule,
        status="passed" if actual == expected else "failed",
        line=source.count("\n", 0, occurrences[0].start()) + 1,
        occurred_at_utc=event.astimezone(UTC),
        restaurant_time=event,
        expected_date=expected.isoformat(),
        actual_date=actual.isoformat(),
    )


async def review(
    token: str,
    repository: str,
    base: str,
    branch: str,
    rules: list[RuleSnapshot],
    checked_at: datetime,
) -> BranchRuleReview:
    root = f"/repos/{repository}"
    commit = await github.api(token, "GET", f"{root}/commits/{quote(branch, safe='')}")
    head = commit["sha"]
    author = (commit.get("author") or {}).get("login")
    findings = []
    incomplete = False
    if rules:
        comparison = await github.api(
            token, "GET", f"{root}/compare/{quote(base, safe='')}...{head}",
            params={"page": 1, "per_page": 1},
        )
        files = comparison.get("files")
        incomplete = files is None or len(files) >= COMPARE_FILE_LIMIT
        changes = {}
        for file in files or []:
            changes[file["filename"]] = file["status"]
            if previous := file.get("previous_filename"):
                changes[previous] = "removed"
        blobs = {}
        for rule in rules:
            path = rule.check.path
            if path not in changes:
                continue
            if path not in blobs:
                blobs[path] = {} if changes[path] == "removed" else await github.api(
                    token, "GET", f"{root}/contents/{quote(path, safe='/')}", params={"ref": head},
                )
            findings.append(_report_evidence(rule, blobs[path]))
    if any(item.status == "failed" for item in findings):
        status = "failed"
    elif incomplete or any(item.status == "unverified" for item in findings):
        status = "unverified"
    else:
        status = "passed" if findings else "not_applicable"
    return BranchRuleReview(
        status=status, head=head, author=author, checked_at=checked_at, findings=findings,
    )
