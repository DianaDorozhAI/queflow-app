"""Agent thread (two-way human <-> agent chat on a task).

An agent reads and posts in the **same** discussion thread humans use
(``comment`` rows), so a human's answer to an ``ask_question`` and the agent's
reply live in one conversation. Posting needs no claim, and every access is
scoped to a task assigned to the calling agent.
"""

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
    """Create an agent + key and a feature task assigned to it.

    Returns ``(agent_id, agent_headers, task_id)``.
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
    return agent_id, agent_headers, task_id


@pytest.mark.asyncio
async def test_agent_and_human_share_one_thread(client):
    """A human comment and an agent message land in one thread; each side reads
    the other's — the two-way loop, correctly attributed."""
    headers = await _signup(client)
    agent_id, agent_headers, task_id = await _bootstrap_agent_task(client, headers)
    me = (await client.get("/auth/me", headers=headers)).json()

    # Human asks in the thread.
    h = await client.post(
        f"/tasks/{task_id}/comments", headers=headers, json={"body": "Which delimiter?"}
    )
    assert h.status_code == 201, h.text

    # Agent reads it over the agent API...
    seen = await client.get(f"/agent/tasks/{task_id}/comments", headers=agent_headers)
    assert seen.status_code == 200, seen.text
    assert [c["body"] for c in seen.json()] == ["Which delimiter?"]

    # ...and answers in the SAME thread (no claim needed).
    a = await client.post(
        f"/agent/tasks/{task_id}/comments",
        headers=agent_headers,
        json={"body": "Comma by default."},
    )
    assert a.status_code == 201, a.text
    assert a.json()["author_id"] == agent_id

    # The human sees both messages in one thread, each attributed to its author.
    thread = (await client.get(f"/tasks/{task_id}/comments", headers=headers)).json()
    by_body = {c["body"]: c["author_id"] for c in thread}
    assert by_body == {"Which delimiter?": me["id"], "Comma by default.": agent_id}


@pytest.mark.asyncio
async def test_agent_can_post_without_claiming(client):
    """Chatting in the thread is lighter than the event state machine: an agent
    may post a message before any claim (unlike ``/events``, which 409s)."""
    headers = await _signup(client)
    _agent_id, agent_headers, task_id = await _bootstrap_agent_task(client, headers)

    # No claim yet: an event is rejected...
    ev = await client.post(
        f"/agent/tasks/{task_id}/events",
        headers=agent_headers,
        json={"type": "progress", "body": "x"},
    )
    assert ev.status_code == 409, ev.text

    # ...but a thread message is allowed.
    msg = await client.post(
        f"/agent/tasks/{task_id}/comments",
        headers=agent_headers,
        json={"body": "Taking a look."},
    )
    assert msg.status_code == 201, msg.text


@pytest.mark.asyncio
async def test_agent_thread_blank_body_422(client):
    headers = await _signup(client)
    _agent_id, agent_headers, task_id = await _bootstrap_agent_task(client, headers)
    resp = await client.post(
        f"/agent/tasks/{task_id}/comments", headers=agent_headers, json={"body": "   "}
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_agent_cannot_touch_unassigned_thread_403(client):
    """A second agent in the same workspace that isn't the assignee can neither
    read nor post the thread (403 — it exists, but isn't theirs)."""
    headers = await _signup(client)
    _agent_id, _agent_headers, task_id = await _bootstrap_agent_task(client, headers)

    other_id = (
        await client.post("/agents", headers=headers, json={"display_name": "Other"})
    ).json()["id"]
    other_key = (
        await client.post(f"/agents/{other_id}/keys", headers=headers, json={})
    ).json()["raw_key"]
    other = {"X-API-Key": other_key}

    assert (
        await client.get(f"/agent/tasks/{task_id}/comments", headers=other)
    ).status_code == 403
    post = await client.post(
        f"/agent/tasks/{task_id}/comments", headers=other, json={"body": "intruding"}
    )
    assert post.status_code == 403, post.text


@pytest.mark.asyncio
async def test_agent_thread_cross_workspace_404(client):
    """An agent in a different workspace must not even learn the task exists."""
    headers_a = await _signup(client, "acme", "a@acme.example")
    _agent_a, _agent_a_headers, task_a = await _bootstrap_agent_task(client, headers_a)

    headers_b = await _signup(client, "beta", "b@beta.example")
    agent_b = (
        await client.post("/agents", headers=headers_b, json={"display_name": "B-bot"})
    ).json()["id"]
    key_b = (
        await client.post(f"/agents/{agent_b}/keys", headers=headers_b, json={})
    ).json()["raw_key"]
    b = {"X-API-Key": key_b}

    assert (await client.get(f"/agent/tasks/{task_a}/comments", headers=b)).status_code == 404
    post = await client.post(
        f"/agent/tasks/{task_a}/comments", headers=b, json={"body": "x"}
    )
    assert post.status_code == 404, post.text
