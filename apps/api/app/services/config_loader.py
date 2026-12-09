"""Load a product-structure YAML config into a workspace.

Pipeline: read YAML -> validate against ``config/product-structure.schema.json``
(jsonschema) -> idempotently upsert the ``product``, its ``product_area`` tree
(setting ``level_name`` from ``area_levels[depth]`` and a readable ``path``),
and its ``task_type`` rows.

Idempotency key is ``(workspace_id, product.name)``: re-running with the same
config is a no-op-equivalent (the product is updated in place and its areas /
task types are rebuilt to match the config exactly).
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml
from jsonschema import Draft202012Validator
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, ProductArea, Sprint, Task, TaskType, Workspace


def _find_repo_root() -> Path:
    """Directory containing ``config/`` — the repo root in the dev tree, ``/app``
    in the container image. Walk up from this file instead of hard-coding a
    parent depth: the depth differs between dev and the image, and a fixed
    ``parents[N]`` raised IndexError at import inside the container."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config" / "product-structure.schema.json").exists():
            return parent
    return here.parent  # never raise at import; config reads fail clearly later


_REPO_ROOT = _find_repo_root()
_SCHEMA_PATH = _REPO_ROOT / "config" / "product-structure.schema.json"

# Default workflow when the config omits ``statuses`` (mirrors the schema doc
# and the contract's GET /products/{id}/statuses fallback).
DEFAULT_STATUSES: list[dict[str, str]] = [
    {"id": "backlog", "name": "Backlog", "category": "backlog"},
    {"id": "todo", "name": "To do", "category": "unstarted"},
    {"id": "in_progress", "name": "In progress", "category": "started"},
    {"id": "awaiting_review", "name": "Awaiting review", "category": "started"},
    {"id": "review", "name": "In review", "category": "started"},
    {"id": "done", "name": "Done", "category": "completed"},
]


class ConfigError(ValueError):
    """Raised when the product-structure config is missing or invalid."""


@functools.lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    with _SCHEMA_PATH.open(encoding="utf-8") as fh:
        schema = json.load(fh)
    return Draft202012Validator(schema)


def load_config_file(path: str | Path) -> dict[str, Any]:
    """Read + parse + schema-validate a config file. Raises ``ConfigError``."""
    p = Path(path)
    if not p.is_absolute():
        # Resolve relative paths (e.g. the default "./config/...") against the
        # repo root so the loader works regardless of process CWD.
        candidate = (_REPO_ROOT / p).resolve()
        p = candidate if candidate.exists() else p.resolve()
    if not p.exists():
        raise ConfigError(f"product config not found: {path}")
    with p.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return validate_config(data)


def validate_config(data: Any) -> dict[str, Any]:
    """Validate an already-parsed config object against the JSON schema."""
    if not isinstance(data, dict):
        raise ConfigError("product config must be a mapping at the top level")
    errors = sorted(_validator().iter_errors(data), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        loc = "/".join(str(x) for x in first.path) or "<root>"
        raise ConfigError(f"invalid product config at {loc}: {first.message}")
    return data


def get_statuses(config: dict[str, Any]) -> list[dict[str, Any]]:
    """The product's statuses from config, or the default workflow."""
    statuses = config.get("statuses")
    if statuses:
        return [{"id": s["id"], "name": s["name"], "category": s.get("category")} for s in statuses]
    return [dict(s) for s in DEFAULT_STATUSES]


@functools.lru_cache(maxsize=1)
def _load_default_config_cached(path: str) -> dict[str, Any]:
    return load_config_file(path)


def get_workspace_statuses() -> list[dict[str, Any]]:
    """Statuses for the deployment's product config (``settings.product_config``).

    In this increment every workspace is seeded from the same config file, and
    statuses are not persisted per-product, so they are derived from that file
    (falling back to the default workflow if the file is unreadable). This
    matches the contract: "from config ``statuses``, else the default workflow".
    """
    # Imported lazily to avoid a config import at module load.
    from app.config import settings

    try:
        config = _load_default_config_cached(settings.product_config)
    except ConfigError:
        return [dict(s) for s in DEFAULT_STATUSES]
    return get_statuses(config)


async def load_config_into_workspace(
    session: AsyncSession,
    workspace_id: UUID,
    config: dict[str, Any],
) -> Product:
    """Upsert the product + area tree + task types described by ``config``.

    Idempotent per (workspace_id, product name): an existing product with the
    same name is updated and its areas / task types rebuilt to match.
    """
    product_cfg = config["product"]
    name = product_cfg["name"]
    area_levels = list(product_cfg["area_levels"])

    await session.execute(select(Workspace.id).where(Workspace.id == workspace_id).with_for_update())
    existing = list((await session.scalars(
        select(Product).where(Product.workspace_id == workspace_id).order_by(Product.id).with_for_update()
    )).all())
    product = next((item for item in existing if item.name == name), None)

    if product is None:
        # No product with this exact name. If the workspace already has exactly
        # ONE product under a different name (e.g. an earlier config — "Acme
        # Analytics" before the RU "RIQ" config), RENAME it in place instead of
        # creating a second product. Critical: Task.product_id is FK ON DELETE
        # CASCADE, so we must reuse the existing Product row (update it), never
        # delete it — deleting would wipe the workspace's tasks. Renaming keeps
        # the same product.id, so tasks stay attached; only the areas/task-types
        # are rebuilt below (task.area_id is SET NULL, task.type is a string key,
        # so tasks survive the rebuild).
        if len(existing) == 1:
            product = existing[0]
            product.name = name
            product.area_levels = area_levels
            await session.execute(delete(ProductArea).where(ProductArea.product_id == product.id))
            await session.execute(delete(TaskType).where(TaskType.product_id == product.id))
            await session.flush()
        else:
            product = Product(workspace_id=workspace_id, name=name, area_levels=area_levels)
            session.add(product)
            await session.flush()  # assign product.id
    else:
        product.area_levels = area_levels
        # Rebuild children so a re-run reflects the current config exactly.
        await session.execute(delete(ProductArea).where(ProductArea.product_id == product.id))
        await session.execute(delete(TaskType).where(TaskType.product_id == product.id))
        await session.flush()

    # Move children before deleting old products. The canonical sprint stays
    # active when one exists. Otherwise keep the most recent active sprint.
    other_ids = [item.id for item in existing if item.id != product.id]
    if other_ids:
        active = list((await session.scalars(
            select(Sprint.id)
            .where(Sprint.workspace_id == workspace_id, Sprint.product_id.in_([product.id, *other_ids]),
                   Sprint.state == "active")
            .order_by((Sprint.product_id == product.id).desc(), Sprint.starts_on.desc(), Sprint.id)
        )).all())
        if len(active) > 1:
            await session.execute(update(Sprint).where(Sprint.id.in_(active[1:])).values(state="planned"))
        await session.execute(
            update(Sprint)
            .where(Sprint.workspace_id == workspace_id, Sprint.product_id.in_(other_ids))
            .values(product_id=product.id)
        )
        await session.execute(
            update(Task)
            .where(Task.workspace_id == workspace_id, Task.product_id.in_(other_ids))
            .values(product_id=product.id, area_id=None)
        )
        await session.execute(delete(Product).where(Product.id.in_(other_ids)))
        await session.flush()

    await _insert_area_tree(
        session,
        product.id,
        config.get("areas", []),
        area_levels,
        parent_id=None,
        depth=0,
        prefix=(),
    )
    _insert_task_types(session, product.id, config["task_types"])
    await session.flush()
    return product


async def _insert_area_tree(
    session: AsyncSession,
    product_id: UUID,
    nodes: list[dict[str, Any]],
    area_levels: list[str],
    *,
    parent_id: UUID | None,
    depth: int,
    prefix: tuple[str, ...],
) -> None:
    """Recursively insert area nodes, setting level_name + readable path."""
    level_name = area_levels[depth] if depth < len(area_levels) else None
    for node in nodes:
        node_name = node["name"]
        path_parts = (*prefix, node_name)
        area = ProductArea(
            product_id=product_id,
            parent_id=parent_id,
            level_name=level_name,
            name=node_name,
            path=" / ".join(path_parts),
        )
        session.add(area)
        await session.flush()  # assign area.id for children's parent_id
        children = node.get("children") or []
        if children:
            await _insert_area_tree(
                session,
                product_id,
                children,
                area_levels,
                parent_id=area.id,
                depth=depth + 1,
                prefix=path_parts,
            )


def _insert_task_types(
    session: AsyncSession, product_id: UUID, task_types: list[dict[str, Any]]
) -> None:
    for tt in task_types:
        session.add(
            TaskType(
                product_id=product_id,
                key=tt["id"],  # config "id" is the stable key (e.g. "bug")
                name=tt["name"],
                description=tt.get("description"),
                default_assignee_kind=tt.get("default_assignee_kind", "any"),
                create_fields=tt.get("create_fields", []),
                detail_fields=tt.get("detail_fields", []),
            )
        )


def config_area_paths(areas: list[dict[str, Any]], prefix: tuple[str, ...] = ()) -> list[str]:
    """Flatten a config's area tree to ' / '-joined paths — the same shape stored
    as ``ProductArea.path`` — so a workspace's persisted areas can be compared to
    a config."""
    out: list[str] = []
    for node in areas:
        path = (*prefix, node["name"])
        out.append(" / ".join(path))
        out.extend(config_area_paths(node.get("children") or [], path))
    return out


async def workspace_matches_config(
    session: AsyncSession, workspace_id: UUID, config: dict[str, Any]
) -> bool:
    """True when the workspace's persisted product already matches ``config``:
    same product name, same task-type ``(key, name)`` set, and same area paths.

    Compares CONTENT (not just the product name), so editing the config — adding
    a task type, renaming an area, etc. — makes this return False on the next
    login/embed and the change self-applies. Returns True once re-applied, so it
    does NOT trigger a re-seed on every request."""
    product = (
        await session.execute(
            select(Product).where(
                Product.workspace_id == workspace_id,
                Product.name == config["product"]["name"],
            )
        )
    ).scalar_one_or_none()
    if product is None:
        return False
    # More than one product in the workspace → needs consolidation (treat as
    # stale so the reseed merges the extra product into the canonical one).
    other = (
        await session.execute(
            select(Product.id).where(
                Product.workspace_id == workspace_id, Product.id != product.id
            )
        )
    ).first()
    if other is not None:
        return False
    want_types = sorted((t["id"], t["name"]) for t in config["task_types"])
    have_types = sorted(
        (tt.key, tt.name)
        for tt in (
            await session.execute(select(TaskType).where(TaskType.product_id == product.id))
        )
        .scalars()
        .all()
    )
    if want_types != have_types:
        return False
    want_paths = sorted(config_area_paths(config.get("areas", [])))
    have_paths = sorted(
        a.path
        for a in (
            await session.execute(
                select(ProductArea).where(ProductArea.product_id == product.id)
            )
        )
        .scalars()
        .all()
    )
    return want_paths == have_paths
