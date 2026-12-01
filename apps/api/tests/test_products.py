"""Config load + products/areas/task-types/statuses endpoints."""

from __future__ import annotations

import pytest

from tests.test_auth import SIGNUP


async def auth_headers(client) -> dict[str, str]:
    resp = await client.post("/auth/signup", json=SIGNUP)
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _max_depth(nodes, depth=1):
    best = depth if nodes else 0
    for n in nodes:
        if n.get("children"):
            best = max(best, _max_depth(n["children"], depth + 1))
    return best


@pytest.mark.asyncio
async def test_products_listed_after_signup(client):
    headers = await auth_headers(client)
    resp = await client.get("/products", headers=headers)
    assert resp.status_code == 200, resp.text
    products = resp.json()
    assert len(products) == 1
    assert products[0]["name"] == "Acme Analytics"
    assert products[0]["area_levels"] == ["Module", "Page", "Component"]


@pytest.mark.asyncio
async def test_area_tree_is_nested_with_expected_depth(client):
    headers = await auth_headers(client)
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]

    resp = await client.get(f"/products/{product_id}/areas", headers=headers)
    assert resp.status_code == 200, resp.text
    tree = resp.json()
    # Example config: Analytics > Dashboard > {KPI cards, Revenue chart} -> depth 3.
    assert _max_depth(tree) == 3
    top_names = {n["name"] for n in tree}
    assert {"Analytics", "Inventory", "Settings"} <= top_names

    analytics = next(n for n in tree if n["name"] == "Analytics")
    assert analytics["level_name"] == "Module"
    dashboard = next(c for c in analytics["children"] if c["name"] == "Dashboard")
    assert dashboard["level_name"] == "Page"
    leaf_names = {c["name"] for c in dashboard["children"]}
    assert {"KPI cards", "Revenue chart"} == leaf_names
    assert dashboard["children"][0]["level_name"] == "Component"


@pytest.mark.asyncio
async def test_task_types_carry_create_fields(client):
    headers = await auth_headers(client)
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]

    resp = await client.get(f"/products/{product_id}/task-types", headers=headers)
    assert resp.status_code == 200, resp.text
    types = {t["key"]: t for t in resp.json()}
    assert {"bug", "feature", "new_section", "refactor"} <= set(types)

    bug = types["bug"]
    field_types = [f["type"] for f in bug["create_fields"]]
    assert "area_picker" in field_types
    assert "assignee_picker" in field_types
    # The value-bearing required field from the example config.
    desc = next(f for f in bug["create_fields"] if f.get("key") == "description")
    assert desc["required"] is True


@pytest.mark.asyncio
async def test_statuses_come_from_config(client):
    headers = await auth_headers(client)
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]

    resp = await client.get(f"/products/{product_id}/statuses", headers=headers)
    assert resp.status_code == 200, resp.text
    ids = [s["id"] for s in resp.json()]
    # example.yaml overrides the workflow and includes awaiting_review.
    assert "awaiting_review" in ids
    assert ids[0] == "backlog"
    assert ids[-1] == "done"
