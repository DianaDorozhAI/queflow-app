"""Task CRUD, product-aware create validation, soft delete, workspace isolation."""

from __future__ import annotations

import pytest


async def _signup(client, slug: str, email: str) -> dict[str, str]:
    body = {
        "workspace_name": f"WS {slug}",
        "slug": slug,
        "email": email,
        "password": "supersecret1",
        "display_name": "Owner",
    }
    resp = await client.post("/auth/signup", json=body)
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _bootstrap(client, slug="acme", email="owner@acme.example"):
    """Sign up and return (headers, product_id, an area_id, the member_id)."""
    headers = await _signup(client, slug, email)
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    me = (await client.get("/auth/me", headers=headers)).json()
    # Grab a leaf area for the picker.
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    return headers, product_id, area_id, me["id"]


@pytest.mark.asyncio
async def test_new_section_needs_only_a_title_in_bundled_template(client, session_factory):
    from sqlalchemy import select

    from app.models import TaskType

    headers, product_id, _, _ = await _bootstrap(client)
    async with session_factory.begin() as session:
        task_type = await session.scalar(select(TaskType).where(TaskType.key == "new_section"))
        task_type.create_fields = [
            {**field, "required": True} if field.get("key") in {"section_name", "rationale"} else field
            for field in task_type.create_fields
        ]
    types = (await client.get(f"/products/{product_id}/task-types", headers=headers)).json()
    fields = next(task_type["create_fields"] for task_type in types if task_type["key"] == "new_section")
    assert not any(field.get("required", False) for field in fields)
    created = await client.post("/tasks", headers=headers, json={
        "product_id": product_id, "type_key": "new_section", "title": "Weekly reports",
    })
    assert created.status_code == 201, created.text


@pytest.mark.asyncio
async def test_create_bug_requires_description_area_and_assignee(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)

    # Missing required value-bearing field "description" -> 422.
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "bug",
            "title": "Broken chart",
            "area_id": area_id,
            "assignee_id": member_id,
            "custom_fields": {},
        },
    )
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"].lower()
    assert "description" in detail or "what happened" in detail


@pytest.mark.asyncio
async def test_create_bug_missing_required_area_422(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "bug",
            "title": "No area",
            "assignee_id": member_id,
            "custom_fields": {"description": "it broke"},
        },
    )
    assert resp.status_code == 422, resp.text
    assert "area_id" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_create_bug_missing_required_assignee_422(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "bug",
            "title": "No assignee",
            "area_id": area_id,
            "custom_fields": {"description": "it broke"},
        },
    )
    assert resp.status_code == 422, resp.text
    assert "assignee_id" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_create_valid_bug_succeeds(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "bug",
            "title": "Revenue chart misrenders",
            "area_id": area_id,
            "assignee_id": member_id,
            "priority": "high",
            "custom_fields": {"description": "Bars overlap on Safari", "severity": "high"},
        },
    )
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["status"] == "backlog"
    assert task["priority"] == "high"
    assert task["type_key"] == "bug"
    assert task["area_id"] == area_id
    assert task["assignee_id"] == member_id
    assert task["reporter_id"] == member_id
    assert task["area_path"]  # derived, non-empty
    assert task["custom_fields"]["description"].startswith("Bars overlap")
    assert task["created_at"] and task["updated_at"]


@pytest.mark.asyncio
async def test_create_mirrors_primary_long_text_into_description(client):
    """The type's first long_text field (bug → "What happened") is mirrored onto
    the task's ``description`` so it shows on the task face without copy-paste —
    while the custom field itself is preserved."""
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "bug",
            "title": "Revenue chart misrenders",
            "area_id": area_id,
            "assignee_id": member_id,
            "custom_fields": {"description": "Bars overlap on Safari", "severity": "low"},
        },
    )
    assert resp.status_code == 201, resp.text
    task = resp.json()
    # Mirrored onto the face…
    assert task["description"] == "Bars overlap on Safari"
    # …and still available as the type's own field.
    assert task["custom_fields"]["description"] == "Bars overlap on Safari"


@pytest.mark.asyncio
async def test_explicit_description_is_not_overwritten(client):
    """An explicit top-level description wins over the derived one."""
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "Dark mode",
            "area_id": area_id,
            "description": "Explicit summary",
            "custom_fields": {"what": "Add a dark theme"},
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["description"] == "Explicit summary"


@pytest.mark.asyncio
async def test_create_with_explicit_status(client):
    """A chosen workflow status is honored instead of the forced "backlog"."""
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "Ship it to review",
            "area_id": area_id,
            "status": "review",
            "custom_fields": {"what": "Add a dark theme"},
        },
    )
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["status"] == "review"
    # Description still auto-filled from the primary "What to add" field.
    assert task["description"] == "Add a dark theme"


@pytest.mark.asyncio
async def test_create_with_invalid_status_422(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "Bad status",
            "area_id": area_id,
            "status": "not_a_status",
            "custom_fields": {"what": "x"},
        },
    )
    assert resp.status_code == 422, resp.text
    assert "status" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_process_creation_and_parent_cycle(client):
    """PATCHing a parent that is a descendant closes a cycle → 422 (guards the
    raw API; the web UI hides parent editing for processes)."""
    headers, product_id, _, _ = await _bootstrap(client)
    process_ids = []
    for title in ("Proc A", "Proc B"):
        created = await client.post("/tasks", headers=headers, json={
            "product_id": product_id, "type_key": "process", "title": title,
        })
        assert created.status_code == 201, created.text
        process_ids.append(created.json()["id"])
    a, b = process_ids

    # A under B — fine (B is a process, no cycle).
    r1 = await client.patch(f"/tasks/{a}", headers=headers, json={"parent_id": b})
    assert r1.status_code == 200, r1.text

    # B under A — closes the cycle A→B→A → 422.
    r2 = await client.patch(f"/tasks/{b}", headers=headers, json={"parent_id": a})
    assert r2.status_code == 422, r2.text
    assert "cycle" in r2.json()["detail"].lower()


@pytest.mark.asyncio
async def test_create_unknown_type_422(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={"product_id": product_id, "type_key": "nope", "title": "x"},
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_create_area_from_other_product_rejected(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    # A made-up area id that does not belong to the product.
    import uuid

    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "feat",
            "area_id": str(uuid.uuid4()),
            "custom_fields": {"what": "do thing"},
        },
    )
    assert resp.status_code == 422, resp.text
    assert "area_id" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_full_crud_and_soft_delete(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    created = (
        await client.post(
            "/tasks",
            headers=headers,
            json={
                "product_id": product_id,
                "type_key": "feature",
                "title": "Add export",
                "area_id": area_id,
                "custom_fields": {"what": "CSV export"},
            },
        )
    ).json()
    task_id = created["id"]

    # GET detail
    got = await client.get(f"/tasks/{task_id}", headers=headers)
    assert got.status_code == 200
    assert got.json()["title"] == "Add export"

    # PATCH: move status + priority + clear nothing
    patched = await client.patch(
        f"/tasks/{task_id}",
        headers=headers,
        json={"status": "in_progress", "priority": "low", "board_order": 5},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "in_progress"
    assert patched.json()["priority"] == "low"
    assert patched.json()["board_order"] == 5

    # PATCH invalid status -> 422
    bad = await client.patch(f"/tasks/{task_id}", headers=headers, json={"status": "not_a_status"})
    assert bad.status_code == 422, bad.text

    # List shows the task
    listing = await client.get("/tasks", headers=headers)
    assert listing.status_code == 200
    assert any(t["id"] == task_id for t in listing.json())

    # DELETE (soft)
    deleted = await client.delete(f"/tasks/{task_id}", headers=headers)
    assert deleted.status_code == 204

    # Now 404 on detail and absent from list
    assert (await client.get(f"/tasks/{task_id}", headers=headers)).status_code == 404
    listing2 = await client.get("/tasks", headers=headers)
    assert all(t["id"] != task_id for t in listing2.json())


@pytest.mark.asyncio
async def test_list_filters_by_status_and_product(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    base = {
        "product_id": product_id,
        "type_key": "feature",
        "area_id": area_id,
        "custom_fields": {"what": "x"},
    }
    t1 = (await client.post("/tasks", headers=headers, json={**base, "title": "A"})).json()
    await client.post("/tasks", headers=headers, json={**base, "title": "B"})
    await client.patch(f"/tasks/{t1['id']}", headers=headers, json={"status": "done"})

    done = await client.get("/tasks?status=done", headers=headers)
    assert done.status_code == 200
    assert [t["id"] for t in done.json()] == [t1["id"]]

    by_product = await client.get(f"/tasks?product_id={product_id}", headers=headers)
    assert by_product.status_code == 200
    assert len(by_product.json()) == 2


@pytest.mark.asyncio
async def test_workspace_isolation(client):
    # Workspace A creates a task.
    headers_a, product_a, area_a, member_a = await _bootstrap(client, "acme", "a@acme.example")
    task_a = (
        await client.post(
            "/tasks",
            headers=headers_a,
            json={
                "product_id": product_a,
                "type_key": "feature",
                "title": "Secret A",
                "area_id": area_a,
                "custom_fields": {"what": "x"},
            },
        )
    ).json()

    # Workspace B is a different tenant.
    headers_b, product_b, area_b, member_b = await _bootstrap(client, "beta", "b@beta.example")

    # B cannot see A's task by id...
    assert (await client.get(f"/tasks/{task_a['id']}", headers=headers_b)).status_code == 404
    # ...nor in its list...
    listing_b = await client.get("/tasks", headers=headers_b)
    assert all(t["id"] != task_a["id"] for t in listing_b.json())
    # ...nor patch/delete it.
    assert (
        await client.patch(f"/tasks/{task_a['id']}", headers=headers_b, json={"title": "hijack"})
    ).status_code == 404
    assert (await client.delete(f"/tasks/{task_a['id']}", headers=headers_b)).status_code == 404

    # B cannot read A's product structure either.
    assert (await client.get(f"/products/{product_a}/areas", headers=headers_b)).status_code == 404
    # B cannot assign A's member to a B task.
    cross = await client.post(
        "/tasks",
        headers=headers_b,
        json={
            "product_id": product_b,
            "type_key": "feature",
            "title": "cross-assign",
            "area_id": area_b,
            "assignee_id": member_a,
            "custom_fields": {"what": "x"},
        },
    )
    assert cross.status_code == 422, cross.text
    assert "assignee_id" in cross.json()["detail"]


@pytest.mark.asyncio
async def test_members_endpoint_lists_workspace_members(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    resp = await client.get("/members", headers=headers)
    assert resp.status_code == 200, resp.text
    members = resp.json()
    assert any(m["id"] == member_id for m in members)
    assert all("email" in m and "kind" in m for m in members)
