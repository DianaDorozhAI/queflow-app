"""Products & structure endpoints: products list, area tree, task types, statuses."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Member, Product, ProductArea, TaskType
from app.schemas.product import AreaNode, ProductSummary, StatusOut, TaskTypeOut
from app.services.auth import get_current_member
from app.services.config_loader import get_workspace_statuses
from app.services.tasks import get_product_for_workspace, task_creation_fields

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProductSummary])
async def list_products(
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[ProductSummary]:
    products = (
        (
            await session.execute(
                select(Product)
                .where(Product.workspace_id == current.workspace_id)
                .order_by(Product.name)
            )
        )
        .scalars()
        .all()
    )
    return [ProductSummary.model_validate(p) for p in products]


@router.get("/{product_id}/areas", response_model=list[AreaNode])
async def list_areas(
    product_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[AreaNode]:
    # Scope check: product must belong to the caller's workspace.
    await get_product_for_workspace(session, product_id, current.workspace_id)

    rows = (
        (
            await session.execute(
                select(ProductArea)
                .where(ProductArea.product_id == product_id)
                .order_by(ProductArea.path)
            )
        )
        .scalars()
        .all()
    )
    return _build_area_tree(rows)


@router.get("/{product_id}/task-types", response_model=list[TaskTypeOut])
async def list_task_types(
    product_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[TaskTypeOut]:
    await get_product_for_workspace(session, product_id, current.workspace_id)

    rows = (
        (
            await session.execute(
                select(TaskType).where(TaskType.product_id == product_id).order_by(TaskType.name)
            )
        )
        .scalars()
        .all()
    )
    return [
        TaskTypeOut(
            key=t.key,
            name=t.name,
            description=t.description,
            default_assignee_kind=t.default_assignee_kind,
            create_fields=task_creation_fields(t),
            detail_fields=t.detail_fields or [],
        )
        for t in rows
    ]


@router.get("/{product_id}/statuses", response_model=list[StatusOut])
async def list_statuses(
    product_id: UUID,
    current: Annotated[Member, Depends(get_current_member)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[StatusOut]:
    await get_product_for_workspace(session, product_id, current.workspace_id)
    return [StatusOut(**s) for s in get_workspace_statuses()]


def _build_area_tree(rows: list[ProductArea]) -> list[AreaNode]:
    """Assemble flat area rows into a nested tree, preserving path order."""
    nodes: dict[UUID, AreaNode] = {}
    children_of: dict[UUID | None, list[AreaNode]] = {}

    for row in rows:
        nodes[row.id] = AreaNode(id=row.id, name=row.name, level_name=row.level_name, children=[])

    for row in rows:
        node = nodes[row.id]
        children_of.setdefault(row.parent_id, []).append(node)

    # Attach children to their parents.
    for row in rows:
        node = nodes[row.id]
        node.children = children_of.get(row.id, [])

    return children_of.get(None, [])
