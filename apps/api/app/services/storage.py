"""Attachment blob storage.

The rest of the app depends on the blob operations here. Where bytes actually
live (local disk now, S3 later) is an
implementation detail selected by ``settings.storage_backend``.

Storage keys are derived from workspace + attachment UUIDs (never from a
user-supplied path), so there is no path-traversal surface; ``load_bytes`` also
re-checks that the resolved path stays under the storage root as defence in depth.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import anyio

from app.config import settings


class StorageError(RuntimeError):
    """Storage backend failure (missing object, unsupported backend, path escape)."""


def _local_root() -> Path:
    return Path(settings.storage_local_path).resolve()


def storage_key(workspace_id: UUID, attachment_id: UUID, filename: str) -> str:
    """A stable, traversal-safe key ``<workspace>/<attachment><ext>``.

    Only the extension is taken from the (untrusted) filename — lower-cased,
    length-bounded, and rejected if it smuggles a path separator.
    """
    ext = Path(filename).suffix.lower()
    if len(ext) > 16 or "/" in ext or "\\" in ext:
        ext = ""
    return f"{workspace_id}/{attachment_id}{ext}"


async def save_bytes(key: str, data: bytes) -> None:
    if settings.storage_backend != "local":
        raise StorageError(f"storage_backend {settings.storage_backend!r} is not implemented")
    dest = _local_root() / key

    def _write() -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    await anyio.to_thread.run_sync(_write)


def _local_blob(key: str) -> Path:
    if settings.storage_backend != "local":
        raise StorageError(f"storage_backend {settings.storage_backend!r} is not implemented")
    root = _local_root()
    src = (root / key).resolve()
    if not src.is_relative_to(root):  # keys are UUID-derived; this is belt-and-braces
        raise StorageError("resolved path escapes storage root")
    return src


async def load_bytes(key: str) -> bytes:
    src = _local_blob(key)

    def _read() -> bytes:
        return src.read_bytes()

    try:
        return await anyio.to_thread.run_sync(_read)
    except FileNotFoundError as exc:
        raise StorageError(f"attachment blob missing: {key}") from exc


async def delete_bytes(key: str) -> None:
    src = _local_blob(key)
    await anyio.to_thread.run_sync(lambda: src.unlink(missing_ok=True))
