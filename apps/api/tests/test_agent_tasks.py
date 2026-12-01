"""Agent task API: list, claim (atomic/idempotent/cross-agent), events
(state machine + task.status=awaiting_review on done), and strict
agent-scoping (an agent cannot act on a task it isn't assigned)."""

from __future__ import annotations

import pytest


async def _signup(client, slug="acme", email="owner@acme.example") -> dict[str, str]:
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


async def _bootstrap_agent_task(client, headers):
    """Create an agent + key, and a feature task assigned to that agent.

    Returns ``(agent_id, agent_headers, task_id, product_id, area_id)``.
    """
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]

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
                "title": "Add CSV export",
                "area_id": area_id,
                "assignee_id": agent_id,
                "custom_fields": {"what": "export to CSV"},
            },
        )
    ).json()["id"]
    return agent_id, agent_headers, task_id, product_id, area_id


# --- auth gate --------------------------------------------------------------
@pytest.mark.asyncio
async def test_agent_api_requires_api_key(client):
    assert (await client.get("/agent/tasks")).status_code == 401
    bad = await client.get("/agent/tasks", headers={"X-API-Key": "qf_bad_key"})
    assert bad.status_code == 401


# --- list -------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_returns_only_assigned_open_tasks(client):
    headers = await _signup(client)
    agent_id, agent_headers, task_id, product_id, area_id = await _bootstrap_agent_task(
        client, headers
    )

    # A second task assigned to the human (not the agent) must not appear.
    me = (await client.get("/auth/me", headers=headers)).json()
    await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "Human task",
            "area_id": area_id,
            "assignee_id": me["id"],
            "custom_fields": {"what": "x"},
        },
    )

    listing = await client.get("/agent/tasks", headers=agent_headers)
    assert listing.status_code == 200, listing.text
    ids = [t["id"] for t in listing.json()]
    assert ids == [task_id]


# --- claim ------------------------------------------------------------------
@pytest.mark.asyncio
async def test_claim_creates_session_and_moves_to_in_progress(client):
    headers = await _signup(client)
    agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)

    resp = await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "active"

    # Task moved backlog -> in_progress, and a "claimed" activity exists.
    detail = (await client.get(f"/agent/tasks/{task_id}", headers=agent_headers)).json()
    assert detail["task"]["status"] == "in_progress"
    assert detail["session"]["state"] == "active"
    assert any(a["type"] == "action" and a["body"] == "claimed" for a in detail["activities"])


@pytest.mark.asyncio
async def test_claim_is_idempotent(client):
    headers = await _signup(client)
    agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)

    first = (await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)).json()
    second = (await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)).json()
    # Same session id; no duplicate "claimed" activities.
    assert first["id"] == second["id"]

    detail = (await client.get(f"/agent/tasks/{task_id}", headers=agent_headers)).json()
    claimed = [a for a in detail["activities"] if a["body"] == "claimed"]
    assert len(claimed) == 1


@pytest.mark.asyncio
async def test_claim_cross_agent_is_403(client):
    headers = await _signup(client)
    _agent_id, _agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)

    # A second agent in the SAME workspace, with its own key, is not the assignee.
    other_id = (
        await client.post("/agents", headers=headers, json={"display_name": "Other"})
    ).json()["id"]
    other_key = (
        await client.post(f"/agents/{other_id}/keys", headers=headers, json={})
    ).json()["raw_key"]
    other_headers = {"X-API-Key": other_key}

    resp = await client.post(f"/agent/tasks/{task_id}/claim", headers=other_headers)
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_claim_cross_workspace_is_404(client):
    headers_a = await _signup(client, "acme", "a@acme.example")
    _agent_a, _agent_a_headers, task_a, *_ = await _bootstrap_agent_task(client, headers_a)

    # An agent in a DIFFERENT workspace must not even learn the task exists.
    headers_b = await _signup(client, "beta", "b@beta.example")
    agent_b = (
        await client.post("/agents", headers=headers_b, json={"display_name": "B-bot"})
    ).json()["id"]
    key_b = (
        await client.post(f"/agents/{agent_b}/keys", headers=headers_b, json={})
    ).json()["raw_key"]

    resp = await client.post(
        f"/agent/tasks/{task_a}/claim", headers={"X-API-Key": key_b}
    )
    assert resp.status_code == 404, resp.text
    # ...and it can't read the detail either.
    assert (
        await client.get(f"/agent/tasks/{task_a}", headers={"X-API-Key": key_b})
    ).status_code == 404


# --- events / state machine -------------------------------------------------
@pytest.mark.asyncio
async def test_event_before_claim_is_409(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "progress", "body": "halfway"},
    )
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_progress_keeps_session_active(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "progress", "body": "halfway done"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["session_state"] == "active"
    assert data["activity"]["type"] == "progress"
    assert data["activity"]["body"] == "halfway done"


@pytest.mark.asyncio
async def test_question_moves_session_to_awaiting_input_and_maps_to_elicitation(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "question", "body": "Which delimiter?"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["session_state"] == "awaiting_input"
    # question -> stored as the ``elicitation`` activity type.
    assert data["activity"]["type"] == "elicitation"


@pytest.mark.asyncio
async def test_blocker_moves_session_to_awaiting_input(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "blocker", "body": "Need DB credentials"},
    )
    assert resp.json()["session_state"] == "awaiting_input"
    assert resp.json()["activity"]["type"] == "blocker"


@pytest.mark.asyncio
async def test_done_sets_session_done_and_task_awaiting_review(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "done", "body": "Shipped"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["session_state"] == "done"

    # The human sees the task awaiting review now.
    task = (await client.get(f"/tasks/{task_id}", headers=headers)).json()
    assert task["status"] == "awaiting_review"

    # After done, the session is terminal — a further event needs a re-claim.
    after = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "progress", "body": "oops"},
    )
    assert after.status_code == 409


@pytest.mark.asyncio
async def test_done_does_not_overwrite_a_humans_intervening_status(client):
    """If a human moves the task off ``in_progress`` while the agent works,
    a later ``done`` must NOT clobber that status — but the session still ends."""
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)  # -> in_progress

    # Human intervenes: pulls it into review.
    patched = await client.patch(f"/tasks/{task_id}", headers=headers, json={"status": "review"})
    assert patched.status_code == 200, patched.text

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "done", "body": "done my part"},
    )
    assert resp.status_code == 200, resp.text
    # Session ends, but the human's status wins.
    assert resp.json()["session_state"] == "done"
    task = (await client.get(f"/tasks/{task_id}", headers=headers)).json()
    assert task["status"] == "review"


@pytest.mark.asyncio
async def test_invalid_event_type_is_422(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "nonsense"},
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_oversized_event_body_is_422(client):
    """Event body is length-bounded (anti unbounded-storage / oversized send)."""
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "progress", "body": "x" * 8001},
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_agent_cannot_event_on_unassigned_task(client):
    headers = await _signup(client)
    _agent_id, _agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)

    other_id = (
        await client.post("/agents", headers=headers, json={"display_name": "Other"})
    ).json()["id"]
    other_key = (
        await client.post(f"/agents/{other_id}/keys", headers=headers, json={})
    ).json()["raw_key"]

    resp = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers={"X-API-Key": other_key},
        json={"type": "progress", "body": "intruding"},
    )
    assert resp.status_code == 403, resp.text


# --- human activity view (GET /tasks/{id}/activity, JWT) --------------------
@pytest.mark.asyncio
async def test_human_activity_requires_jwt(client):
    headers = await _signup(client)
    _agent_id, _agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)
    # No bearer -> 401. (An agent API key is NOT accepted here.)
    assert (await client.get(f"/tasks/{task_id}/activity")).status_code == 401


@pytest.mark.asyncio
async def test_human_activity_null_session_before_claim(client):
    headers = await _signup(client)
    _agent_id, _agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)

    resp = await client.get(f"/tasks/{task_id}/activity", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["session"] is None
    assert body["activities"] == []


@pytest.mark.asyncio
async def test_human_activity_shows_agent_session_and_timeline(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id, *_ = await _bootstrap_agent_task(client, headers)

    # Agent claims and reports; the human reads the same timeline back.
    await client.post(f"/agent/tasks/{task_id}/claim", headers=agent_headers)
    await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "progress", "body": "wiring it up"},
    )
    await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "question", "body": "Comma or tab?"},
    )

    resp = await client.get(f"/tasks/{task_id}/activity", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["session"]["state"] == "awaiting_input"
    types = [a["type"] for a in body["activities"]]
    # claimed(action) -> progress -> elicitation(=question), in chronological order.
    assert types == ["action", "progress", "elicitation"]
    assert all("created_at" in a for a in body["activities"])


@pytest.mark.asyncio
async def test_human_activity_cross_workspace_is_404(client):
    headers_a = await _signup(client, "acme", "a@acme.example")
    _agent_a, _agent_a_headers, task_a, *_ = await _bootstrap_agent_task(client, headers_a)

    headers_b = await _signup(client, "beta", "b@beta.example")
    # B must not read A's task activity (404, no existence leak).
    assert (await client.get(f"/tasks/{task_a}/activity", headers=headers_b)).status_code == 404
