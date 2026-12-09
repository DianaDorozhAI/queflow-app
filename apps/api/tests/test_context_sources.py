import pytest
from cryptography.fernet import Fernet
from test_agent_tasks import _bootstrap_agent_task, _signup

from app.config import settings
from app.services import ai_workflows, model_provider


@pytest.mark.asyncio
async def test_context_document_rule_follows_task_into_new_ai_attempt(client, monkeypatch):
    async def complete(**_):
        return "OK"

    monkeypatch.setattr(settings, "model_encryption_key", Fernet.generate_key().decode())
    monkeypatch.setattr(model_provider, "complete", complete)
    owner = await _signup(client)
    another = await _signup(client, slug="unrelated", email="owner@unrelated.example")
    _, _, source_id, product_id, area_id = await _bootstrap_agent_task(client, owner)
    document = await client.post(f"/tasks/{source_id}/attachments", headers=owner, files={
        "file": ("report-spec.txt", "Use the restaurant time zone.", "text/plain"),
    })
    assert document.status_code == 201
    file_id = document.json()["id"]
    library = f"/products/{product_id}/context-attachments"
    assert (await client.get(library, headers=another)).status_code == 404
    metadata = (await client.get(library, headers=owner)).json()
    assert [(item["id"], item["task_id"], item["filename"]) for item in metadata] == [
        (file_id, source_id, "report-spec.txt"),
    ]

    target = await client.post("/tasks", headers=owner, json={
        "product_id": product_id, "area_id": area_id, "type_key": "feature",
        "title": "Чистые продажи в дневном отчёте", "custom_fields": {"what": "Daily net sales"},
    })
    target_id = target.json()["id"]
    body = {"text": "Use the restaurant time zone.", "source_attachment_id": file_id}
    wrong_task = await client.post(f"/tasks/{target_id}/project-rules", headers=owner, json=body)
    assert wrong_task.status_code == 422
    created = await client.post(f"/tasks/{source_id}/project-rules", headers=owner, json=body)
    assert created.status_code == 201
    assert created.json()["source_attachment_id"] == file_id
    rule_id = created.json()["id"]
    links = f"/tasks/{target_id}/linked-project-rules"
    assert (await client.put(f"{links}/{rule_id}", headers=another)).status_code == 404
    for _ in range(2):
        assert (await client.put(f"{links}/{rule_id}", headers=owner)).status_code == 204
    assert (await client.get(links, headers=owner)).json() == [rule_id]
    search = f"/products/{product_id}/rules/{rule_id}/tasks"
    assert (await client.get(search, headers=another, params={"q": target_id})).status_code == 404
    for query in ("", "ПРОДАЖИ", "#" + target_id[:8], target_id):
        response = await client.get(search, headers=owner, params={"q": query})
        assert [(item["id"], item["linked"]) for item in response.json()] == [(target_id, True)]

    assert (await client.put("/ai/connection", headers=owner,
                             json={"api_key": "test-key", "model": "test-model"})).status_code == 200
    profile = await client.post("/ai/profiles", headers=owner, json={"name": "Worker", "instructions": "Check the task."})
    run = await client.post(f"/ai/tasks/{target_id}/start", headers=owner, json={"worker_id": profile.json()["id"]})
    assert run.status_code == 201
    assert [rule["id"] for rule in run.json()["attempts"][0]["project_rules"]] == [rule_id]

    assert (await client.delete(f"{links}/{rule_id}", headers=owner)).status_code == 204
    assert (await client.get(links, headers=owner)).json() == []
    assert (await client.get(search, headers=owner)).json() == []
    assert (await client.get(search, headers=owner, params={"q": target_id})).json()[0]["linked"] is False
    assert (await client.put(f"{links}/{rule_id}", headers=owner)).status_code == 204
    assert (await client.patch(f"/products/{product_id}/rules/{rule_id}", headers=owner,
                               json={"is_archived": True})).status_code == 200
    assert (await client.get(links, headers=owner)).json() == []


@pytest.mark.asyncio
async def test_project_documents_are_opt_in_and_visible_to_new_attempts(client, session_factory, monkeypatch):
    worker_contexts = []

    async def complete(**kwargs):
        if kwargs.get("context"):
            worker_contexts.append(kwargs["context"])
        return "OK"

    monkeypatch.setattr(settings, "model_encryption_key", Fernet.generate_key().decode())
    monkeypatch.setattr(model_provider, "complete", complete)
    owner = await _signup(client)
    another = await _signup(client, slug="unrelated", email="owner@unrelated.example")
    _, _, task_id, product_id, area_id = await _bootstrap_agent_task(client, owner)
    assert (await client.patch(f"/tasks/{task_id}", headers=owner, json={"assignee_id": None})).status_code == 200
    library = f"/products/{product_id}/context-documents"
    content = b"# Report rules\nUse the restaurant time zone."
    created = await client.post(library, headers=owner, files={"file": ("report.md", content, "text/markdown")})
    assert created.status_code == 201
    doc = created.json()
    assert doc["use_for_ai"] is False
    doc_url = f"{library}/{doc['id']}"
    assert (await client.get(library, headers=another)).status_code == 404
    assert (await client.get(f"{doc_url}/download", headers=another)).status_code == 404
    assert (await client.get(f"{doc_url}/download", headers=owner)).content == content
    assert (await client.patch(doc_url, headers=owner, json={"use_for_ai": True})).status_code == 200
    updated = (await client.patch(doc_url, headers=owner, json={"tags": ["Analytics", "analytics", "Reports"]})).json()
    assert updated["use_for_ai"] is True
    assert updated["tags"] == ["Analytics", "Reports"]
    rule = await client.post(f"{doc_url}/rules", headers=owner, json={"text": "Use the restaurant time zone."})
    assert rule.status_code == 201
    assert rule.json()["source_document_id"] == doc["id"]

    assert (await client.put("/ai/connection", headers=owner,
                             json={"api_key": "test-key", "model": "test-model"})).status_code == 200
    profile = (await client.post("/ai/profiles", headers=owner, json={"name": "Worker", "instructions": "Check the task."})).json()
    run = await client.post(f"/ai/tasks/{task_id}/start", headers=owner, json={"worker_id": profile["id"]})
    assert run.status_code == 201
    assert [item["id"] for item in run.json()["attempts"][0]["project_documents"]] == [doc["id"]]
    assert await ai_workflows.process_next(session_factory)
    assert any("Use the restaurant time zone." in context for context in worker_contexts)

    assert (await client.patch(doc_url, headers=owner, json={"use_for_ai": False})).status_code == 200
    target = (await client.post("/tasks", headers=owner, json={
        "product_id": product_id, "area_id": area_id, "type_key": "feature",
        "title": "New sales report", "custom_fields": {"what": "Daily net sales"},
    })).json()
    newer = await client.post(f"/ai/tasks/{target['id']}/start", headers=owner, json={"worker_id": profile["id"]})
    assert newer.status_code == 201
    assert newer.json()["attempts"][0]["project_documents"] == []

    assert (await client.delete(doc_url, headers=another)).status_code == 404
    assert (await client.delete(doc_url, headers=owner)).status_code == 204
    assert (await client.get(library, headers=owner)).json() == []
    assert (await client.get(f"{doc_url}/download", headers=owner)).status_code == 404
    remaining = (await client.get(f"/products/{product_id}/rules", headers=owner)).json()
    assert [(item["id"], item["source_document_id"]) for item in remaining] == [(rule.json()["id"], None)]
