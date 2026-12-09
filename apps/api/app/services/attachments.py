"""Attachment domain logic shared by the human REST routes, the agent REST
routes, and the MCP ``read_attachment`` tool.

Responsibilities: validate an upload (type allow-list + size cap), persist the
blob + DB row, and read attachments back. Authorization is the *caller's* job —
routes pass in an already-scoped ``Task`` (owned by the workspace, or assigned to
the agent), and these helpers never widen that scope.
"""

from __future__ import annotations

import mimetypes
from urllib.parse import quote
from uuid import UUID

from fastapi import HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Attachment, Comment, Task
from app.services import storage

# Images are the headline — agents read screenshots via vision. A few text/doc
# types are allowed so agents can also pull logs/specs. Everything else is rejected.
IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
TEXT_MIMES = frozenset({"text/plain", "text/markdown", "text/csv", "application/json"})
# Voice notes recorded in the thread — browser MediaRecorder emits webm/ogg; the
# rest cover uploaded audio files.
AUDIO_MIMES = frozenset(
    {"audio/webm", "audio/ogg", "audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav"}
)
ALLOWED_MIMES = IMAGE_MIMES | TEXT_MIMES | AUDIO_MIMES | frozenset({"application/pdf"})

# Fallback extension->MIME when the client doesn't send a usable Content-Type.
_EXT_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
}


def max_bytes() -> int:
    return settings.max_attachment_mb * 1024 * 1024


def is_image(mime: str | None) -> bool:
    return mime in IMAGE_MIMES


def _clean_filename(filename: str | None) -> str:
    """Strip any path components a client may have sent; bound the length."""
    return (filename or "file").replace("\\", "/").rsplit("/", 1)[-1][:255] or "file"


def validate_upload(filename: str | None, declared_mime: str | None, data: bytes) -> tuple[str, str]:
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty file.")
    if len(data) > max_bytes():
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File too large (max {settings.max_attachment_mb} MB).",
        )
    name = _clean_filename(filename)
    return name, resolve_mime(name, declared_mime)


def resolve_mime(filename: str, declared: str | None) -> str:
    """Pick the effective MIME: a usable declared type wins, else guess from the
    extension. Raise 415 if the result isn't in the allow-list."""
    candidate = (declared or "").split(";")[0].strip().lower()
    if candidate not in ALLOWED_MIMES:
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        candidate = _EXT_MIME.get(ext) or (mimetypes.guess_type(filename)[0] or "")
    if candidate not in ALLOWED_MIMES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported file type '{declared or candidate or 'unknown'}'. "
                f"Allowed: {', '.join(sorted(ALLOWED_MIMES))}."
            ),
        )
    return candidate


async def create_for_task(
    session: AsyncSession,
    *,
    task: Task,
    uploader_id: UUID | None,
    filename: str | None,
    declared_mime: str | None,
    data: bytes,
) -> Attachment:
    """Validate, persist the blob, and insert the attachment row.

    ``task`` must already be authorized for the caller. Raises 400 (empty),
    413 (too large), or 415 (disallowed type). The blob is written to storage
    after the row is flushed (to get its id); if the surrounding transaction
    later rolls back, the orphan blob is harmless and can be swept later.
    """
    clean_name, mime = validate_upload(filename, declared_mime, data)

    att = Attachment(
        task_id=task.id,
        comment_id=None,
        file_url="",  # set after we know the id-derived storage key
        filename=clean_name,
        mime=mime,
        size_bytes=len(data),
        uploaded_by=uploader_id,
    )
    session.add(att)
    await session.flush()  # assign att.id

    key = storage.storage_key(task.workspace_id, att.id, clean_name)
    await storage.save_bytes(key, data)
    att.file_url = key
    await session.flush()
    return att


async def create_for_comment(
    session: AsyncSession,
    *,
    comment: Comment,
    workspace_id: UUID,
    uploader_id: UUID | None,
    filename: str | None,
    declared_mime: str | None,
    data: bytes,
) -> Attachment:
    """Validate, persist the blob, and insert an attachment row bound to a
    ``comment`` (the discussion-thread analog of :func:`create_for_task`).

    ``comment`` must already be authorized for the caller; ``workspace_id`` is
    the owning task's workspace (used only for the storage key). Same 400/413/415
    rules as the task variant.
    """
    clean_name, mime = validate_upload(filename, declared_mime, data)

    att = Attachment(
        task_id=None,
        comment_id=comment.id,
        file_url="",  # set after we know the id-derived storage key
        filename=clean_name,
        mime=mime,
        size_bytes=len(data),
        uploaded_by=uploader_id,
    )
    session.add(att)
    await session.flush()  # assign att.id

    key = storage.storage_key(workspace_id, att.id, clean_name)
    await storage.save_bytes(key, data)
    att.file_url = key
    await session.flush()
    return att


async def list_for_comment(session: AsyncSession, comment_id: UUID) -> list[Attachment]:
    rows = await session.execute(
        select(Attachment)
        .where(Attachment.comment_id == comment_id)
        .order_by(Attachment.created_at)
    )
    return list(rows.scalars().all())


async def get_for_comment(
    session: AsyncSession, comment_id: UUID, attachment_id: UUID
) -> Attachment:
    att = (
        await session.execute(
            select(Attachment).where(
                Attachment.id == attachment_id,
                Attachment.comment_id == comment_id,
            )
        )
    ).scalar_one_or_none()
    if att is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
    return att


async def list_for_task(session: AsyncSession, task_id: UUID) -> list[Attachment]:
    rows = await session.execute(
        select(Attachment)
        .where(Attachment.task_id == task_id)
        .order_by(Attachment.created_at)
    )
    return list(rows.scalars().all())


async def get_for_task(session: AsyncSession, task_id: UUID, attachment_id: UUID) -> Attachment:
    att = (
        await session.execute(
            select(Attachment).where(
                Attachment.id == attachment_id,
                Attachment.task_id == task_id,
            )
        )
    ).scalar_one_or_none()
    if att is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
    return att


async def load_raw(att) -> bytes:
    """The attachment's bytes. A missing/unreadable blob is surfaced as 404 (the
    row exists but the object is gone) rather than a 500."""
    try:
        return await storage.load_bytes(att.file_url)
    except storage.StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Attachment blob missing"
        ) from exc


async def snapshot_for_run(session: AsyncSession, task_id: UUID) -> list[dict]:
    return await snapshot_text_files(await list_for_task(session, task_id))


async def snapshot_text_files(records) -> list[dict]:
    """Capture bounded text and record the reason when a file cannot be supplied."""
    remaining = 20_000
    files = []
    for att in records:
        state = "unsupported"
        text = None
        if att.mime in TEXT_MIMES:
            if not remaining or (att.size_bytes or 0) > 96_000:
                state = "limit"
            else:
                try:
                    data = await load_raw(att)
                    if len(data) > 96_000:
                        state = "limit"
                    else:
                        source = data.decode("utf-8-sig").strip()
                        if source and "\0" not in source:
                            text = source[:min(remaining, 6_000)]
                            remaining -= len(text)
                            state = "truncated" if len(text) < len(source) else "included"
                        else:
                            state = "unreadable"
                except (HTTPException, UnicodeDecodeError):
                    state = "unreadable"
        files.append({"id": str(att.id), "name": att.filename, "state": state, "text": text})
    return files


async def download_response(att) -> Response:
    """A ready-to-return download Response (shared by the human + agent routes).
    Served inline with a UTF-8-safe filename so non-ASCII names survive."""
    data = await load_raw(att)
    return Response(
        content=data,
        media_type=att.mime or "application/octet-stream",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(att.filename)}"},
    )
