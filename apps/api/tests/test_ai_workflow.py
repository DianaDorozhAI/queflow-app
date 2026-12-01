"""Exercise the normal setup, queue, review, and human decision API."""

import json

import pytest
from cryptography.fernet import Fernet
from test_agent_tasks import _bootstrap_agent_task, _signup

from app.config import settings
from app.models import ModelConnection
from app.services import ai_workflows, model_provider


@pytest.mark.asyncio
async def test_launch_templates_are_reusable_and_private(client, monkeypatch):
    monkeypatch.setattr(settings, "model_encryption_key", Fernet.generate_key().decode())

    async def fake_complete(**_):
        return "OK"

    monkeypatch.setattr(model_provider, "complete", fake_complete)
    owner = await _signup(client)
    stranger = await _signup(client, slug="unrelated", email="owner@unrelated.example")
    connection = {"api_key": "test-provider-key", "model": "worker-model"}
    for member in (owner, stranger):
        saved = await client.put("/ai/connection", headers=member, json=connection)
        assert saved.status_code == 200
    _, agent, task_id, _, _ = await _bootstrap_agent_task(client, owner)
    assert (
        await client.patch(f"/tasks/{task_id}", headers=owner, json={"assignee_id": None})
    ).status_code == 200

    profiles = []
    for name in ("Analyst", "Reviewer"):
        response = await client.post(
            "/ai/profiles", headers=owner, json={"name": name, "instructions": "Check the task."}
        )
        assert response.status_code == 201
        profiles.append(response.json()["id"])
    worker, reviewer = profiles
    body = {"name": " Weekly analysis ", "worker_id": worker, "reviewer_id": reviewer}
    path = "/ai/templates"
    saved = await client.post(path, headers=owner, json=body)
    assert saved.status_code == 201 and saved.json()["name"] == "Weekly analysis"
    template = saved.json()
    template_path = f"{path}/{template['id']}"
    assert (await client.get(path, headers=owner)).json() == [template]
    assert (await client.get(path, headers=stranger)).json() == []
    assert (await client.get(path, headers=agent)).status_code == 401
    assert (await client.put(template_path, headers=stranger, json=body)).status_code == 404
    assert (await client.delete(template_path, headers=stranger)).status_code == 404
    assert (await client.post(path, headers=stranger, json=body)).status_code == 404
    duplicate_agent = {**body, "reviewer_id": worker}
    assert (await client.post(path, headers=owner, json=duplicate_agent)).status_code == 422

    workflow = f"/ai/tasks/{task_id}"
    assert (await client.get(workflow, headers=owner)).json()["attempts"] == []
    changed = await client.put(
        template_path, headers=owner, json={**body, "name": "Solo analysis", "reviewer_id": None}
    )
    assert changed.status_code == 200 and changed.json()["reviewer_id"] is None
    selection = {
        key: changed.json()[key] for key in ("worker_id", "reviewer_id")
    }
    started = await client.post(f"{workflow}/start", headers=owner, json=selection)
    assert started.status_code == 201 and started.json()["attempts"][0]["reviewer"] is None
    assert (await client.delete(template_path, headers=owner)).status_code == 204
    assert (await client.get(path, headers=owner)).json() == []
    assert len((await client.get(workflow, headers=owner)).json()["attempts"]) == 1


@pytest.mark.asyncio
async def test_managed_workflow_with_human_rework(client, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "model_encryption_key", Fernet.generate_key().decode())
    contexts = []

    async def fake_complete(
        *, key, model, instructions, context, max_tokens=1700, json_result=False
    ):
        assert key == "test-provider-key"
        if max_tokens == 16:
            return "OK"
        contexts.append((model, instructions, json.loads(context)))
        if json_result:
            return (
                '{"verdict":"ready","findings":"The draft matches the task.","evidence":["Title"]}'
            )
        return "Draft for human review"

    monkeypatch.setattr(model_provider, "complete", fake_complete)
    human = await _signup(client)
    stranger = await _signup(client, slug="unrelated", email="owner@unrelated.example")
    _, agent, task_id, _, _ = await _bootstrap_agent_task(client, human)
    task_path = f"/tasks/{task_id}"
    assert (
        await client.patch(task_path, headers=human, json={"assignee_id": None})
    ).status_code == 200
    workflow = f"/ai/tasks/{task_id}"

    connected = await client.put(
        "/ai/connection",
        headers=human,
        json={"api_key": "test-provider-key", "model": "worker-model"},
    )
    assert connected.status_code == 200 and connected.json()["connected"]
    assert "test-provider-key" not in connected.text
    async with session_factory() as session:
        owner_id = (await client.get("/auth/me", headers=human)).json()["id"]
        from uuid import UUID

        connection = await session.get(ModelConnection, UUID(owner_id))
        assert connection.encrypted_key != "test-provider-key"

    worker = (
        await client.post(
            "/ai/profiles", headers=human, json={"name": "Writer", "instructions": "Write a draft."}
        )
    ).json()
    reviewer = (
        await client.post(
            "/ai/profiles",
            headers=human,
            json={
                "name": "Reviewer",
                "instructions": "Inspect the facts.",
                "model": "review-model",
            },
        )
    ).json()
    assert (await client.get(workflow, headers=stranger)).status_code == 404
    assert (await client.get(workflow, headers=agent)).status_code == 401
    assert (
        await client.post(
            f"{workflow}/start",
            headers=human,
            json={"worker_id": worker["id"], "reviewer_id": worker["id"]},
        )
    ).status_code == 422

    assignment = {"worker_id": worker["id"], "reviewer_id": reviewer["id"]}
    started = await client.post(f"{workflow}/start", headers=human, json=assignment)
    assert started.status_code == 201
    first_id = started.json()["attempts"][0]["id"]
    assert (
        await client.post(f"{workflow}/start", headers=human, json=assignment)
    ).status_code == 409
    assert (
        await client.patch(task_path, headers=human, json={"status": "done"})
    ).status_code == 409
    assert (
        await client.post(
            f"{workflow}/decision",
            headers=human,
            json={"attempt_id": first_id, "decision": "approve"},
        )
    ).status_code == 409

    assert await ai_workflows.process_next(session_factory)
    assert await ai_workflows.process_next(session_factory)
    current = (await client.get(workflow, headers=human)).json()["attempts"][0]
    assert current["state"] == "approval"
    assert current["review"]["verdict"] == "ready"
    assert (await client.get(task_path, headers=human)).json()["status"] == "awaiting_review"
    assert contexts[0][0] == "worker-model"
    assert contexts[1][0] == "review-model"
    assert contexts[1][2]["draft_to_review"] == "Draft for human review"

    decision = {"attempt_id": first_id, "decision": "changes"}
    assert (
        await client.post(f"{workflow}/decision", headers=human, json=decision)
    ).status_code == 422
    revised = await client.post(
        f"{workflow}/decision", headers=human, json={**decision, "feedback": "Include one example."}
    )
    assert revised.status_code == 200
    second, first = revised.json()["attempts"]
    assert first["state"] == "rework" and first["draft"]
    assert await ai_workflows.process_next(session_factory)
    assert await ai_workflows.process_next(session_factory)
    assert contexts[2][2]["feedback"] == "Include one example."
    assert not await ai_workflows.process_next(session_factory)
    approved = await client.post(
        f"{workflow}/decision",
        headers=human,
        json={"attempt_id": second["id"], "decision": "approve"},
    )
    assert approved.status_code == 200
    assert approved.json()["attempts"][0]["state"] == "approved"
    assert (await client.get(task_path, headers=human)).json()["status"] == "done"


@pytest.mark.asyncio
async def test_solo_run_returns_to_the_human_after_rework(client, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "model_encryption_key", Fernet.generate_key().decode())
    inputs = []

    async def fake_complete(
        *, key, model, instructions, context, max_tokens=1700, json_result=False
    ):
        if max_tokens == 16:
            return "OK"
        assert not json_result
        assert instructions.endswith("Summarize customer feedback.")
        inputs.append(json.loads(context))
        return "Summary of feedback"

    monkeypatch.setattr(model_provider, "complete", fake_complete)
    human = await _signup(client)
    _, _, task_id, _, _ = await _bootstrap_agent_task(client, human)
    task_path = f"/tasks/{task_id}"
    workflow = f"/ai/tasks/{task_id}"
    assert (
        await client.patch(task_path, headers=human, json={"assignee_id": None})
    ).status_code == 200
    connected = await client.put(
        "/ai/connection",
        headers=human,
        json={"api_key": "test-provider-key", "model": "worker-model"},
    )
    assert connected.status_code == 200
    analyst = await client.post(
        "/ai/profiles",
        headers=human,
        json={"name": "Feedback analyst", "instructions": "Summarize customer feedback."},
    )
    assert analyst.status_code == 201
    started = await client.post(
        f"{workflow}/start", headers=human, json={"worker_id": analyst.json()["id"]}
    )
    assert started.status_code == 201
    first = started.json()["attempts"][0]
    assert first["reviewer"] is None

    assert await ai_workflows.process_next(session_factory)
    assert not await ai_workflows.process_next(session_factory)
    current = (await client.get(workflow, headers=human)).json()["attempts"][0]
    assert current["state"] == "approval"
    assert current["draft"] == "Summary of feedback" and current["review"] is None
    assert (await client.get(task_path, headers=human)).json()["status"] == "awaiting_review"

    revised = await client.post(
        f"{workflow}/decision",
        headers=human,
        json={"attempt_id": first["id"], "decision": "changes", "feedback": "Add an example."},
    )
    assert revised.status_code == 200
    second = revised.json()["attempts"][0]
    assert await ai_workflows.process_next(session_factory)
    assert not await ai_workflows.process_next(session_factory)
    assert len(inputs) == 2 and inputs[1]["feedback"] == "Add an example."
    approved = await client.post(
        f"{workflow}/decision",
        headers=human,
        json={"attempt_id": second["id"], "decision": "approve"},
    )
    assert approved.status_code == 200
    assert approved.json()["attempts"][0]["reviewer"] is None
    assert (await client.get(task_path, headers=human)).json()["status"] == "done"
