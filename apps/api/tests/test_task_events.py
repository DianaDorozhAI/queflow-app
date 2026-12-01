"""Activity journal: events on create / status / completion / field edits /
assignment / delete, the per-task history and the workspace feed (newest-first,
workspace-scoped), and that AGENT-driven status changes are journaled too."""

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
    """Sign up; return (headers, product_id, a leaf area_id, the member_id)."""
    headers = await _signup(client, slug, email)
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    me = (await client.get("/auth/me", headers=headers)).json()
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    return headers, product_id, area_id, me["id"]


async def _make_feature(client, headers, product_id, area_id, title="Add export"):
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": title,
            "area_id": area_id,
            "custom_fields": {"what": "x"},
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# --- create -----------------------------------------------------------------
@pytest.mark.asyncio
async def test_create_emits_created_event(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)

    events = (await client.get(f"/tasks/{task['id']}/events", headers=headers)).json()
    assert len(events) == 1
    ev = events[0]
    assert ev["kind"] == "created"
    assert ev["task_id"] == task["id"]
    assert ev["task_title"] == "Add export"
    assert ev["actor_id"] == member_id
    assert ev["actor_kind"] == "human"
    assert ev["actor_name"]  # denormalized, non-empty
    assert ev["field"] is None


# --- completion -------------------------------------------------------------
@pytest.mark.asyncio
async def test_patch_status_to_completed_emits_completed(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)

    # "done" is the completed-category status in the example config.
    patched = await client.patch(
        f"/tasks/{task['id']}", headers=headers, json={"status": "done"}
    )
    assert patched.status_code == 200, patched.text

    events = (await client.get(f"/tasks/{task['id']}/events", headers=headers)).json()
    completed = [e for e in events if e["kind"] == "completed"]
    assert len(completed) == 1
    assert completed[0]["field"] == "status"
    assert completed[0]["new_value"] == "done"


@pytest.mark.asyncio
async def test_reopen_emits_reopened(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)

    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"status": "done"})
    # Move back out of the completed category -> "reopened".
    reopened = await client.patch(
        f"/tasks/{task['id']}", headers=headers, json={"status": "in_progress"}
    )
    assert reopened.status_code == 200, reopened.text

    events = (await client.get(f"/tasks/{task['id']}/events", headers=headers)).json()
    kinds = [e["kind"] for e in events]
    assert "reopened" in kinds
    reopened_ev = next(e for e in events if e["kind"] == "reopened")
    assert reopened_ev["old_value"] == "done"
    assert reopened_ev["new_value"] == "in_progress"


# --- field edit -------------------------------------------------------------
@pytest.mark.asyncio
async def test_patch_priority_emits_field_changed(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)  # default priority "medium"

    patched = await client.patch(
        f"/tasks/{task['id']}", headers=headers, json={"priority": "high"}
    )
    assert patched.status_code == 200, patched.text

    events = (await client.get(f"/tasks/{task['id']}/events", headers=headers)).json()
    fc = [e for e in events if e["kind"] == "field_changed" and e["field"] == "priority"]
    assert len(fc) == 1
    assert fc[0]["old_value"] == "medium"
    assert fc[0]["new_value"] == "high"


@pytest.mark.asyncio
async def test_unchanged_field_emits_nothing(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)

    # Patch priority to its current value -> no diff -> no new event.
    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"priority": "medium"})
    events = (await client.get(f"/tasks/{task['id']}/events", headers=headers)).json()
    assert [e["kind"] for e in events] == ["created"]


# --- assignment -------------------------------------------------------------
@pytest.mark.asyncio
async def test_assign_then_unassign(client):
    headers, product_id, area_id, member_id = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)

    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"assignee_id": member_id})
    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"assignee_id": None})

    events = (await client.get(f"/tasks/{task['id']}/events", headers=headers)).json()
    kinds = [e["kind"] for e in events]
    assert "assigned" in kinds
    assert "unassigned" in kinds
    assigned = next(e for e in events if e["kind"] == "assigned")
    assert assigned["field"] == "assignee_id"
    assert assigned["new_value"] == member_id


# --- workspace feed: ordering + scoping -------------------------------------
@pytest.mark.asyncio
async def test_workspace_feed_newest_first(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)
    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"priority": "high"})
    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"status": "done"})

    feed = (await client.get("/events", headers=headers)).json()
    kinds = [e["kind"] for e in feed]
    assert set(kinds) == {"created", "field_changed", "completed"}
    # Newest-first: created_at is non-increasing down the list. (On the
    # second-granularity SQLite test clock several rows can share a timestamp,
    # so we assert the sort invariant rather than fixed positions; Postgres has
    # microsecond resolution across the three separate request-transactions.)
    timestamps = [e["created_at"] for e in feed]
    assert timestamps == sorted(timestamps, reverse=True)


@pytest.mark.asyncio
async def test_workspace_feed_is_workspace_scoped(client):
    # Workspace A activity.
    headers_a, product_a, area_a, _ = await _bootstrap(client, "acme", "a@acme.example")
    task_a = await _make_feature(client, headers_a, product_a, area_a, title="A secret")
    await client.patch(f"/tasks/{task_a['id']}", headers=headers_a, json={"status": "done"})

    # Workspace B is a separate tenant.
    headers_b, product_b, area_b, _ = await _bootstrap(client, "beta", "b@beta.example")
    await _make_feature(client, headers_b, product_b, area_b, title="B only")

    feed_b = (await client.get("/events", headers=headers_b)).json()
    # No A events leak into B's feed.
    assert all(e["task_id"] != task_a["id"] for e in feed_b)
    assert all(e["task_title"] != "A secret" for e in feed_b)
    assert [e["task_title"] for e in feed_b] == ["B only"]

    # And B cannot read A's per-task history (404, no existence leak).
    cross = await client.get(f"/tasks/{task_a['id']}/events", headers=headers_b)
    assert cross.status_code == 404


@pytest.mark.asyncio
async def test_feed_filter_by_kind(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)
    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"status": "done"})

    only_completed = (await client.get("/events?kind=completed", headers=headers)).json()
    assert [e["kind"] for e in only_completed] == ["completed"]


# --- delete -----------------------------------------------------------------
@pytest.mark.asyncio
async def test_delete_emits_deleted_in_feed(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    task = await _make_feature(client, headers, product_id, area_id)
    assert (await client.delete(f"/tasks/{task['id']}", headers=headers)).status_code == 204

    # The per-task endpoint 404s for a soft-deleted task, but the workspace feed
    # still carries the "deleted" event.
    feed = (await client.get("/events", headers=headers)).json()
    deleted = [e for e in feed if e["task_id"] == task["id"] and e["kind"] == "deleted"]
    assert len(deleted) == 1


# --- agent-driven changes are journaled -------------------------------------
async def _bootstrap_agent_task(client, headers, product_id, area_id):
    """Create an agent + key and a feature task assigned to it.
    Returns (agent_id, agent_headers, task_id)."""
    agent_id = (
        await client.post("/agents", headers=headers, json={"display_name": "Builder"})
    ).json()["id"]
    raw_key = (
        await client.post(f"/agents/{agent_id}/keys", headers=headers, json={})
    ).json()["raw_key"]
    agent_headers = {"X-API-Key": raw_key}
    task_id = (
        await client.post(
            "/tasks",
            headers=headers,
            json={
                "product_id": product_id,
                "type_key": "feature",
                "title": "Agent work",
                "area_id": area_id,
                "assignee_id": agent_id,
                "custom_fields": {"what": "x"},
            },
        )
    ).json()["id"]
    return agent_id, agent_headers, task_id


@pytest.mark.asyncio
async def test_agent_claim_and_done_are_journaled(client):
    headers, product_id, area_id, _ = await _bootstrap(client)
    agent_id, agent_headers, task_id = await _bootstrap_agent_task(
        client, headers, product_id, area_id
    )

    # Agent claims (backlog -> in_progress) then reports done (-> awaiting_review).
    assert (
        await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)
    ).status_code == 200
    assert (
        await client.post(
            f"/agent/tasks/{task_id}/events",
            headers=agent_headers,
            json={"type": "done", "body": "shipped"},
        )
    ).status_code == 200

    # The human reads the journal: two agent-authored status changes appear.
    events = (await client.get(f"/tasks/{task_id}/events", headers=headers)).json()
    status_events = [e for e in events if e["kind"] == "status_changed"]
    assert len(status_events) == 2
    # Every agent-driven status change is attributed to the agent member.
    assert all(e["actor_id"] == agent_id for e in status_events)
    assert all(e["actor_kind"] == "agent" for e in status_events)
    # Both transitions are recorded (claim and done). Asserted as a set: the two
    # rows can share a created_at on a second-granularity test backend (SQLite),
    # so their relative order isn't guaranteed — the transitions themselves are
    # what matters.
    transitions = {(e["old_value"], e["new_value"]) for e in status_events}
    assert transitions == {("backlog", "in_progress"), ("in_progress", "awaiting_review")}
