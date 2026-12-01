"""CRM-light: company / contact / deal CRUD, workspace isolation, pipeline
stage validation, soft delete, and the task<->deal link.

Same in-memory SQLite recipe as the rest of the suite (conftest). Human JWT only
this increment — agent/MCP access to CRM is a later increment by design.
"""

from __future__ import annotations

import uuid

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


async def _me_id(client, headers) -> str:
    return (await client.get("/auth/me", headers=headers)).json()["id"]


async def _feature_task(client, headers, *, deal_id=None) -> dict:
    """Create a minimal valid 'feature' task (optionally linked to a deal)."""
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    body = {
        "product_id": product_id,
        "type_key": "feature",
        "title": "Linked task",
        "area_id": area_id,
        "custom_fields": {"what": "do thing"},
    }
    if deal_id is not None:
        body["deal_id"] = deal_id
    resp = await client.post("/tasks", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_custom_pipeline_moves_deals_and_isolates_workspaces(client):
    headers = await _signup(client, "stages", "stages@example.com")
    other = await _signup(client, "other-stages", "other@example.com")
    stages_url = "/deals/stages"
    defaults = (await client.get(stages_url, headers=headers)).json()
    assert [stage["id"] for stage in defaults] == ["lead", "qualified", "proposal", "won", "lost"]
    added = await client.post(
        stages_url, headers=headers, json={"name": "Follow-up", "after_stage": "qualified"}
    )
    assert added.status_code == 201
    stage_id = added.json()[2]["id"]
    stage_url = f"{stages_url}/{stage_id}"
    renamed = await client.patch(stage_url, headers=headers, json={"name": "Waiting for reply"})
    assert renamed.status_code == 200 and renamed.json()[2]["name"] == "Waiting for reply"
    created = await client.post(
        "/deals", headers=headers, json={"title": "Deal", "stage": stage_id}
    )
    assert created.status_code == 201
    assert (await client.get(stages_url, headers=other)).json() == defaults
    blocked = await client.delete(stage_url, headers=headers)
    assert blocked.status_code == 409 and blocked.json()["detail"] == "stage_has_deals"
    moved = await client.delete(f"{stage_url}?move_to=proposal", headers=headers)
    assert moved.status_code == 200 and moved.json() == defaults
    deal = await client.get(f"/deals/{created.json()['id']}", headers=headers)
    assert deal.json()["stage"] == "proposal"
    assert (await client.delete(f"{stages_url}/lead", headers=headers)).status_code == 200
    default_deal = await client.post("/deals", headers=headers, json={"title": "New default"})
    assert default_deal.status_code == 201 and default_deal.json()["stage"] == "qualified"


@pytest.mark.asyncio
async def test_csv_import_links_contacts_and_company_lists_tasks_and_sprints(client):
    headers = await _signup(client, "import-test", "import@example.com")
    other = await _signup(client, "other-import", "other@example.com")
    companies_csv = {
        "file": (
            "companies.csv",
            ("Название;Домен;Заметки\n"
             'Север;sever.test;"Проверка; заметка"\n'
             "Дубль;https://www.sever.test/;\n").encode("cp1251"),
            "text/csv",
        )
    }
    preview = await client.post("/companies/import", headers=headers, files=companies_csv)
    assert preview.status_code == 200
    assert preview.json()["ready"] == 1 and preview.json()["duplicates"] == 1
    assert (await client.get("/companies", headers=headers)).json() == []
    imported = await client.post(
        "/companies/import?preview=false", headers=headers, files=companies_csv
    )
    assert imported.status_code == 200 and imported.json()["ready"] == 1
    company = (await client.get("/companies", headers=headers)).json()[0]
    assert company["notes"] == "Проверка; заметка"

    contacts_csv = {
        "file": (
            "contacts.csv",
            ("Name,Company,Email\n"
             "Anna,SEVER.TEST,Anna@example.test\n"
             "Anna again,Север,anna@example.test\n"
             "Orphan,unknown.test,orphan@example.test\n").encode("utf-8-sig"),
            "text/csv",
        )
    }
    result = await client.post(
        "/contacts/import?preview=false", headers=headers, files=contacts_csv
    )
    assert result.status_code == 200
    assert [row["status"] for row in result.json()["rows"]] == ["ready", "duplicate", "invalid"]
    repeated = await client.post(
        "/contacts/import?preview=false", headers=headers, files=contacts_csv
    )
    assert repeated.json()["ready"] == 0
    company_id = company["id"]
    contact = (await client.get(f"/contacts?company_id={company_id}", headers=headers)).json()[0]
    assert contact["display_name"] == "Anna"
    task = await _feature_task(client, headers)
    patch = await client.patch(
        f"/tasks/{task['id']}", headers=headers, json={"company_id": company_id}
    )
    assert patch.status_code == 200
    sprint_data = {
        "name": "Customer sprint",
        "product_id": task["product_id"],
        "company_id": company_id,
        "starts_on": "2026-12-01",
        "ends_on": "2026-12-14",
    }
    sprint = await client.post("/sprints", headers=headers, json=sprint_data)
    assert sprint.status_code == 201 and sprint.json()["company_id"] == company_id
    assert len((await client.get(f"/sprints?company_id={company_id}", headers=headers)).json()) == 1
    assert len((await client.get(f"/tasks?company_id={company_id}", headers=headers)).json()) == 1
    assert (await client.get(f"/sprints?company_id={company_id}", headers=other)).json() == []
    clear = await client.patch(
        f"/sprints/{sprint.json()['id']}", headers=headers, json={"company_id": None}
    )
    assert clear.status_code == 200 and clear.json()["company_id"] is None


# --- Company CRUD ------------------------------------------------------------


@pytest.mark.asyncio
async def test_company_crud_and_soft_delete(client):
    headers = await _signup(client, "acme", "a@acme.example")

    created = await client.post(
        "/companies", headers=headers, json={"name": "JOY", "domain": "joy.ru", "notes": "VIP"}
    )
    assert created.status_code == 201, created.text
    company = created.json()
    assert company["name"] == "JOY"
    assert company["domain"] == "joy.ru"
    assert company["workspace_id"]
    assert company["created_at"] and company["updated_at"]
    cid = company["id"]

    # GET detail
    got = await client.get(f"/companies/{cid}", headers=headers)
    assert got.status_code == 200
    assert got.json()["name"] == "JOY"

    # PATCH partial (only domain) leaves name; null clears notes
    patched = await client.patch(
        f"/companies/{cid}", headers=headers, json={"domain": "joy.com", "notes": None}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "JOY"
    assert patched.json()["domain"] == "joy.com"
    assert patched.json()["notes"] is None

    # List shows it, ordered by name
    listing = await client.get("/companies", headers=headers)
    assert listing.status_code == 200
    assert any(c["id"] == cid for c in listing.json())

    # Soft delete -> 204, then 404 on detail and absent from list
    assert (await client.delete(f"/companies/{cid}", headers=headers)).status_code == 204
    assert (await client.get(f"/companies/{cid}", headers=headers)).status_code == 404
    after = await client.get("/companies", headers=headers)
    assert all(c["id"] != cid for c in after.json())


@pytest.mark.asyncio
async def test_companies_listed_ordered_by_name(client):
    headers = await _signup(client, "acme", "a@acme.example")
    for name in ("Zeta", "Alpha", "Mu"):
        await client.post("/companies", headers=headers, json={"name": name})
    names = [c["name"] for c in (await client.get("/companies", headers=headers)).json()]
    assert names == ["Alpha", "Mu", "Zeta"]


# --- Contact CRUD ------------------------------------------------------------


@pytest.mark.asyncio
async def test_contact_crud_with_company_link_and_filter(client):
    headers = await _signup(client, "acme", "a@acme.example")
    company = (
        await client.post("/companies", headers=headers, json={"name": "JOY"})
    ).json()

    created = await client.post(
        "/contacts",
        headers=headers,
        json={
            "display_name": "Anna Owner",
            "company_id": company["id"],
            "email": "anna@joy.ru",
            "phone": "+7 900 000",
            "title": "CEO",
        },
    )
    assert created.status_code == 201, created.text
    contact = created.json()
    assert contact["display_name"] == "Anna Owner"
    assert contact["company_id"] == company["id"]
    assert contact["title"] == "CEO"
    contact_id = contact["id"]

    # Filter by company_id returns it
    by_company = await client.get(
        f"/contacts?company_id={company['id']}", headers=headers
    )
    assert by_company.status_code == 200
    assert [c["id"] for c in by_company.json()] == [contact_id]

    # PATCH detaches the company (null) and changes title
    patched = await client.patch(
        f"/contacts/{contact_id}",
        headers=headers,
        json={"company_id": None, "title": "Advisor"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["company_id"] is None
    assert patched.json()["title"] == "Advisor"

    # Soft delete hides it
    assert (await client.delete(f"/contacts/{contact_id}", headers=headers)).status_code == 204
    assert (await client.get(f"/contacts/{contact_id}", headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_contact_create_with_foreign_company_404(client):
    headers = await _signup(client, "acme", "a@acme.example")
    other = await _signup(client, "beta", "b@beta.example")
    foreign_company = (
        await client.post("/companies", headers=other, json={"name": "Foreign"})
    ).json()

    resp = await client.post(
        "/contacts",
        headers=headers,
        json={"display_name": "X", "company_id": foreign_company["id"]},
    )
    assert resp.status_code == 404, resp.text
    assert "Company not found" in resp.json()["detail"]


# --- Deal CRUD + pipeline ----------------------------------------------------


@pytest.mark.asyncio
async def test_deal_crud_owner_default_and_company_name(client):
    headers = await _signup(client, "acme", "a@acme.example")
    me_id = await _me_id(client, headers)
    company = (
        await client.post("/companies", headers=headers, json={"name": "JOY"})
    ).json()

    created = await client.post(
        "/deals",
        headers=headers,
        json={
            "title": "JOY annual",
            "company_id": company["id"],
            "value": 34000000,
            "currency": "₽",
        },
    )
    assert created.status_code == 201, created.text
    deal = created.json()
    assert deal["title"] == "JOY annual"
    assert deal["stage"] == "lead"  # default stage
    assert deal["owner_id"] == me_id  # owner defaults to creator
    assert deal["company_name"] == "JOY"  # joined for cards
    assert deal["value"] == 34000000.0  # float on the wire
    assert deal["currency"] == "₽"
    assert deal["board_order"] == 0
    deal_id = deal["id"]

    # GET detail keeps company_name
    got = await client.get(f"/deals/{deal_id}", headers=headers)
    assert got.status_code == 200
    assert got.json()["company_name"] == "JOY"

    # Soft delete hides from list + detail
    assert (await client.delete(f"/deals/{deal_id}", headers=headers)).status_code == 204
    assert (await client.get(f"/deals/{deal_id}", headers=headers)).status_code == 404
    after = await client.get("/deals", headers=headers)
    assert all(d["id"] != deal_id for d in after.json())


@pytest.mark.asyncio
async def test_deal_no_company_has_null_company_name(client):
    headers = await _signup(client, "acme", "a@acme.example")
    deal = (
        await client.post("/deals", headers=headers, json={"title": "Cold lead"})
    ).json()
    assert deal["company_id"] is None
    assert deal["company_name"] is None


@pytest.mark.asyncio
async def test_deal_explicit_owner_must_be_in_workspace(client):
    headers = await _signup(client, "acme", "a@acme.example")
    other = await _signup(client, "beta", "b@beta.example")
    foreign_member = await _me_id(client, other)

    resp = await client.post(
        "/deals", headers=headers, json={"title": "x", "owner_id": foreign_member}
    )
    assert resp.status_code == 422, resp.text
    assert "owner_id" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_deal_invalid_stage_422_on_create_and_patch(client):
    headers = await _signup(client, "acme", "a@acme.example")

    bad_create = await client.post(
        "/deals", headers=headers, json={"title": "x", "stage": "negotiation"}
    )
    assert bad_create.status_code == 422, bad_create.text
    assert "stage" in bad_create.json()["detail"]

    deal = (await client.post("/deals", headers=headers, json={"title": "ok"})).json()
    bad_patch = await client.patch(
        f"/deals/{deal['id']}", headers=headers, json={"stage": "negotiation"}
    )
    assert bad_patch.status_code == 422, bad_patch.text


@pytest.mark.asyncio
async def test_deal_stage_move_and_filters(client):
    headers = await _signup(client, "acme", "a@acme.example")
    company = (
        await client.post("/companies", headers=headers, json={"name": "JOY"})
    ).json()
    d1 = (
        await client.post(
            "/deals", headers=headers, json={"title": "A", "company_id": company["id"]}
        )
    ).json()
    await client.post("/deals", headers=headers, json={"title": "B"})

    # Move d1 to "won"
    moved = await client.patch(
        f"/deals/{d1['id']}", headers=headers, json={"stage": "won", "board_order": 3}
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["stage"] == "won"
    assert moved.json()["board_order"] == 3

    # Filter by stage
    won = await client.get("/deals?stage=won", headers=headers)
    assert [d["id"] for d in won.json()] == [d1["id"]]

    # Filter by company
    by_company = await client.get(f"/deals?company_id={company['id']}", headers=headers)
    assert [d["id"] for d in by_company.json()] == [d1["id"]]


# --- Workspace isolation -----------------------------------------------------


@pytest.mark.asyncio
async def test_workspace_isolation_across_entities(client):
    headers_a = await _signup(client, "acme", "a@acme.example")
    headers_b = await _signup(client, "beta", "b@beta.example")

    company_a = (
        await client.post("/companies", headers=headers_a, json={"name": "Secret A"})
    ).json()
    contact_a = (
        await client.post("/contacts", headers=headers_a, json={"display_name": "Agent A"})
    ).json()
    deal_a = (
        await client.post("/deals", headers=headers_a, json={"title": "Deal A"})
    ).json()

    # B cannot read A's rows by id (404)...
    assert (await client.get(f"/companies/{company_a['id']}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/contacts/{contact_a['id']}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/deals/{deal_a['id']}", headers=headers_b)).status_code == 404

    # ...nor patch/delete them...
    assert (
        await client.patch(
            f"/companies/{company_a['id']}", headers=headers_b, json={"name": "hijack"}
        )
    ).status_code == 404
    assert (
        await client.delete(f"/deals/{deal_a['id']}", headers=headers_b)
    ).status_code == 404

    # ...nor see them in their own (empty) lists.
    assert (await client.get("/companies", headers=headers_b)).json() == []
    assert (await client.get("/contacts", headers=headers_b)).json() == []
    assert (await client.get("/deals", headers=headers_b)).json() == []


# --- Task <-> deal link ------------------------------------------------------


@pytest.mark.asyncio
async def test_task_links_to_deal_create_patch_and_filter(client):
    headers = await _signup(client, "acme", "a@acme.example")
    deal = (await client.post("/deals", headers=headers, json={"title": "JOY"})).json()

    # Create a task already linked to the deal
    linked = await _feature_task(client, headers, deal_id=deal["id"])
    assert linked["deal_id"] == deal["id"]

    # An unlinked task
    unlinked = await _feature_task(client, headers)
    assert unlinked["deal_id"] is None

    # GET /tasks?deal_id= returns only the linked one
    filtered = await client.get(f"/tasks?deal_id={deal['id']}", headers=headers)
    assert filtered.status_code == 200
    assert [t["id"] for t in filtered.json()] == [linked["id"]]

    # PATCH links the previously-unlinked task to the deal
    patched = await client.patch(
        f"/tasks/{unlinked['id']}", headers=headers, json={"deal_id": deal["id"]}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["deal_id"] == deal["id"]

    # PATCH clears the link (null)
    cleared = await client.patch(
        f"/tasks/{linked['id']}", headers=headers, json={"deal_id": None}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["deal_id"] is None


@pytest.mark.asyncio
async def test_task_create_with_cross_workspace_deal_404(client):
    headers_a = await _signup(client, "acme", "a@acme.example")
    headers_b = await _signup(client, "beta", "b@beta.example")
    deal_b = (await client.post("/deals", headers=headers_b, json={"title": "B deal"})).json()

    product_id = (await client.get("/products", headers=headers_a)).json()[0]["id"]
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers_a)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    resp = await client.post(
        "/tasks",
        headers=headers_a,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "x",
            "area_id": area_id,
            "deal_id": deal_b["id"],  # foreign deal
            "custom_fields": {"what": "y"},
        },
    )
    assert resp.status_code == 404, resp.text
    assert "Deal not found" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_task_create_with_nonexistent_deal_404(client):
    headers = await _signup(client, "acme", "a@acme.example")
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "x",
            "area_id": area_id,
            "deal_id": str(uuid.uuid4()),
            "custom_fields": {"what": "y"},
        },
    )
    assert resp.status_code == 404, resp.text


# --- QA regressions (Phase 4 review) ------------------------------------------


@pytest.mark.asyncio
async def test_soft_deleted_company_name_does_not_leak_into_deal(client):
    """QA MAJOR #1: after a company is soft-deleted, its name must disappear
    from ``DealOut.company_name`` (list and detail), not linger forever."""
    headers = await _signup(client, "acme", "a@acme.example")
    company = (
        await client.post("/companies", headers=headers, json={"name": "JOY"})
    ).json()
    deal = (
        await client.post(
            "/deals", headers=headers, json={"title": "Sub", "company_id": company["id"]}
        )
    ).json()
    assert deal["company_name"] == "JOY"

    assert (
        await client.delete(f"/companies/{company['id']}", headers=headers)
    ).status_code == 204

    detail = (await client.get(f"/deals/{deal['id']}", headers=headers)).json()
    assert detail["company_name"] is None
    listed = (await client.get("/deals", headers=headers)).json()
    assert listed[0]["company_name"] is None


@pytest.mark.asyncio
async def test_patch_null_on_non_nullable_fields_is_422(client):
    """QA MAJOR #2: an explicit ``null`` for a NOT NULL column must be a clean
    422, not an IntegrityError 500 — across all three CRM patch routes."""
    headers = await _signup(client, "acme", "a@acme.example")
    company = (await client.post("/companies", headers=headers, json={"name": "JOY"})).json()
    contact = (
        await client.post("/contacts", headers=headers, json={"display_name": "Anna"})
    ).json()
    deal = (await client.post("/deals", headers=headers, json={"title": "Sub"})).json()

    for path, body in (
        (f"/deals/{deal['id']}", {"stage": None}),
        (f"/deals/{deal['id']}", {"title": None}),
        (f"/deals/{deal['id']}", {"board_order": None}),
        (f"/companies/{company['id']}", {"name": None}),
        (f"/contacts/{contact['id']}", {"display_name": None}),
    ):
        resp = await client.patch(path, headers=headers, json=body)
        assert resp.status_code == 422, f"{path} {body} -> {resp.status_code}: {resp.text}"
        assert "cannot be null" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_out_schemas_include_is_deleted(client):
    """QA MINOR #3: the wire shapes carry ``is_deleted`` (the frontend types
    declare it as required)."""
    headers = await _signup(client, "acme", "a@acme.example")
    company = (await client.post("/companies", headers=headers, json={"name": "JOY"})).json()
    contact = (
        await client.post("/contacts", headers=headers, json={"display_name": "Anna"})
    ).json()
    deal = (await client.post("/deals", headers=headers, json={"title": "Sub"})).json()
    assert company["is_deleted"] is False
    assert contact["is_deleted"] is False
    assert deal["is_deleted"] is False
