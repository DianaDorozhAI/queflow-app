"""Config loader unit tests: idempotency and validation."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import Product, ProductArea, Task, TaskType, Workspace, Sprint
from app.services.config_loader import (
    ConfigError,
    load_config_file,
    load_config_into_workspace,
    validate_config,
    workspace_matches_config,
)


async def _count(session, model, **where) -> int:
    stmt = select(func.count()).select_from(model)
    for k, v in where.items():
        stmt = stmt.where(getattr(model, k) == v)
    return (await session.execute(stmt)).scalar_one()


@pytest.mark.asyncio
async def test_load_is_idempotent(db_session):
    ws = Workspace(id=uuid.uuid4(), name="W", slug="w-idem")
    db_session.add(ws)
    await db_session.flush()

    config = load_config_file(settings.product_config)

    await load_config_into_workspace(db_session, ws.id, config)
    await db_session.flush()
    products_1 = await _count(db_session, Product, workspace_id=ws.id)
    p = (
        await db_session.execute(select(Product).where(Product.workspace_id == ws.id))
    ).scalar_one()
    areas_1 = await _count(db_session, ProductArea, product_id=p.id)
    types_1 = await _count(db_session, TaskType, product_id=p.id)

    # Load again — counts must not grow (idempotent per (workspace, name)).
    await load_config_into_workspace(db_session, ws.id, config)
    await db_session.flush()
    products_2 = await _count(db_session, Product, workspace_id=ws.id)
    areas_2 = await _count(db_session, ProductArea, product_id=p.id)
    types_2 = await _count(db_session, TaskType, product_id=p.id)

    assert products_1 == products_2 == 1
    assert areas_1 == areas_2
    assert types_1 == types_2
    assert types_1 == 5  # bug, feature, new_section, refactor, milestone
    # Example tree node count: Analytics, Dashboard, KPI cards, Revenue chart,
    # Reports, Export panel, Inventory, Stock, Balance table, Settings,
    # Team & roles = 11 nodes.
    assert areas_1 == 11


@pytest.mark.asyncio
async def test_reseed_renames_single_product_in_place(db_session):
    """A workspace seeded from one config, then loaded with a DIFFERENT-named
    config (the English→Russian "Acme Analytics" → "RIQ" case), must RENAME the
    existing product in place — NOT create a second one. Reusing the same
    Product row is what keeps existing tasks attached (Task.product_id is
    ON DELETE CASCADE), so we assert the product.id is unchanged."""
    ws = Workspace(id=uuid.uuid4(), name="W", slug="w-rename")
    db_session.add(ws)
    await db_session.flush()

    old_cfg = {
        "product": {"name": "Acme Analytics", "area_levels": ["Module"]},
        "areas": [{"name": "Analytics"}],
        "task_types": [{"id": "bug", "name": "Bug"}],
    }
    new_cfg = {
        "product": {"name": "RIQ", "area_levels": ["Раздел"]},
        "areas": [{"name": "Дашборд"}],
        "task_types": [{"id": "bug", "name": "Баг"}],
    }

    p1 = await load_config_into_workspace(db_session, ws.id, old_cfg)
    await db_session.flush()
    old_id = p1.id

    p2 = await load_config_into_workspace(db_session, ws.id, new_cfg)
    await db_session.flush()

    # Exactly one product, same row reused (renamed), now Russian.
    assert await _count(db_session, Product, workspace_id=ws.id) == 1
    assert p2.id == old_id  # same Product row → tasks' product_id stays valid
    assert p2.name == "RIQ"
    bug = (
        await db_session.execute(select(TaskType).where(TaskType.product_id == p2.id))
    ).scalar_one()
    assert bug.key == "bug" and bug.name == "Баг"


@pytest.mark.asyncio
async def test_area_paths_and_level_names(db_session):
    ws = Workspace(id=uuid.uuid4(), name="W", slug="w-paths")
    db_session.add(ws)
    await db_session.flush()
    config = load_config_file(settings.product_config)
    product = await load_config_into_workspace(db_session, ws.id, config)
    await db_session.flush()

    areas = (
        (await db_session.execute(select(ProductArea).where(ProductArea.product_id == product.id)))
        .scalars()
        .all()
    )
    by_path = {a.path: a for a in areas}
    assert "Analytics / Dashboard / KPI cards" in by_path
    leaf = by_path["Analytics / Dashboard / KPI cards"]
    assert leaf.level_name == "Component"
    assert by_path["Analytics"].level_name == "Module"
    assert by_path["Analytics / Dashboard"].level_name == "Page"


@pytest.mark.asyncio
async def test_workspace_matches_config_detects_drift(db_session):
    """True right after seeding; flips to False when the config changes (adds a
    task type) — this is what makes embed/login self-apply config edits."""
    ws = Workspace(id=uuid.uuid4(), name="W", slug="w-match")
    db_session.add(ws)
    await db_session.flush()
    cfg = {
        "product": {"name": "RIQ", "area_levels": ["Слой", "Раздел"]},
        "areas": [{"name": "Фронтенд", "children": [{"name": "Дашборд"}]}],
        "task_types": [{"id": "bug", "name": "Баг"}],
    }
    await load_config_into_workspace(db_session, ws.id, cfg)
    await db_session.flush()
    assert await workspace_matches_config(db_session, ws.id, cfg) is True

    # Config gains a task type → no longer matches → self-heal will re-seed.
    cfg2 = {**cfg, "task_types": [*cfg["task_types"], {"id": "feature", "name": "Доработка"}]}
    assert await workspace_matches_config(db_session, ws.id, cfg2) is False

    # An area rename also counts as drift.
    cfg3 = {
        **cfg,
        "areas": [{"name": "Фронтенд", "children": [{"name": "Главная"}]}],
    }
    assert await workspace_matches_config(db_session, ws.id, cfg3) is False


@pytest.mark.asyncio
async def test_consolidates_extra_product_moving_tasks_and_sprints(db_session):
    """A workspace with TWO products (a stale 'Acme Analytics' holding a task +
    the configured 'RIQ') must consolidate to ONE product on load — MOVING the
    task to the canonical product, never deleting it (Task.product_id is CASCADE).
    Guards the real data-loss path from the EN→RU split."""
    ws = Workspace(id=uuid.uuid4(), name="W", slug="w-consolidate")
    db_session.add(ws)
    await db_session.flush()
    stale = Product(workspace_id=ws.id, name="Acme Analytics", area_levels=["L"])
    riq = Product(workspace_id=ws.id, name="RIQ", area_levels=["Слой"])
    db_session.add_all([stale, riq])
    await db_session.flush()
    original = Sprint(
        workspace_id=ws.id, product_id=stale.id, name="Legacy sprint",
        starts_on=date(2026, 9, 1), ends_on=date(2026, 9, 14), state="active",
    )
    current = Sprint(
        workspace_id=ws.id, product_id=riq.id, name="Current sprint",
        starts_on=date(2026, 9, 1), ends_on=date(2026, 9, 14), state="active",
    )
    db_session.add_all([original, current])
    await db_session.flush()
    task = Task(
        workspace_id=ws.id, product_id=stale.id, sprint_id=original.id, type_key="bug", title="keep me",
        status="backlog", priority="medium",
    )
    db_session.add(task)
    await db_session.flush()
    task_id = task.id

    cfg = {
        "product": {"name": "RIQ", "area_levels": ["Слой"]},
        "areas": [{"name": "Фронтенд"}],
        "task_types": [{"id": "bug", "name": "Баг"}],
    }
    await load_config_into_workspace(db_session, ws.id, cfg)
    await db_session.flush()

    products = (
        await db_session.execute(select(Product).where(Product.workspace_id == ws.id))
    ).scalars().all()
    assert len(products) == 1 and products[0].name == "RIQ"
    moved = (
        await db_session.execute(select(Task).where(Task.id == task_id))
    ).scalar_one_or_none()
    assert moved is not None, "task must survive consolidation (moved, not deleted)"
    assert moved.product_id == products[0].id
    assert moved.sprint_id == original.id
    await db_session.refresh(original)
    await db_session.refresh(current)
    assert original.product_id == current.product_id == riq.id
    assert (original.state, current.state) == ("planned", "active")


def test_validate_rejects_bad_config():
    with pytest.raises(ConfigError):
        validate_config({"product": {"name": "X"}})  # missing area_levels + task_types


def test_validate_rejects_field_without_key():
    bad = {
        "product": {"name": "X", "area_levels": ["L1"]},
        "task_types": [
            {"id": "bug", "name": "Bug", "create_fields": [{"type": "text"}]}  # text needs key
        ],
    }
    with pytest.raises(ConfigError):
        validate_config(bad)
