"""Verify the managed code review and GitHub publishing stages together."""

import base64
import json

import httpx
import pytest
from cryptography.fernet import Fernet
from test_agent_tasks import _bootstrap_agent_task, _signup

from app.config import settings
from app.services import ai_workflows, github, model_provider


@pytest.mark.asyncio
async def test_review_approved_changes_commit_once_and_open_a_draft_pr(
    client, session_factory, monkeypatch, activate_github
):
    for key in ("github_encryption_key", "model_encryption_key"):
        monkeypatch.setattr(settings, key, Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "github_client_id", "synthetic-client-id")
    base = "a" * 40
    head = base
    tree = "b" * 40
    published_tree = "c" * 40
    sha = "d" * 40
    commit_writes, pr_writes = [], []

    async def transport(method, url, **kwargs):
        nonlocal head
        if url.endswith("/device/code"):
            return {"device_code": "provider-secret", "user_code": "DEMO-CODE", "expires_in": 900}
        if url.endswith("/oauth/access_token"):
            return {"access_token": "personal-token", "expires_in": 28800}
        assert kwargs["headers"]["Authorization"] == "Bearer personal-token"
        path = url.removeprefix(github.API_URL)
        if path == "/user":
            return {"id": 1234, "login": "teammate"}
        if path == "/repos/demo/reports":
            return {"full_name": "demo/reports", "default_branch": "main", "archived": False}
        if "/git/ref/heads/" in path:
            return {"object": {"sha": head if "queflow/" in path else base}}
        if path.endswith("/git/refs"):
            assert method == "POST"
            return {"ref": kwargs["json"]["ref"]}
        if path.endswith("/git/commits/" + base):
            return {"tree": {"sha": tree}}
        if path.endswith("/git/commits/" + sha):
            return {"message": commit_writes[0]["message"], "parents": [{"sha": base}]}
        if path.endswith("/git/trees/" + tree):
            return {"tree": [{"path": "report.py", "mode": "100755", "sha": "file-blob", "size": 28}]}
        if path.endswith("/git/blobs/file-blob"):
            return {"encoding": "base64", "content": base64.b64encode(b"range_days = 7\n").decode()}
        if path.endswith("/git/trees") and method == "POST":
            assert kwargs["json"] == {
                "base_tree": tree, "tree": [
                    {"path": "report.py", "type": "blob", "mode": "100755",
                     "content": "range_days = 14\n"},
                ],
            }
            return {"sha": published_tree}
        if path.endswith("/git/commits") and method == "POST":
            commit_writes.append(kwargs["json"])
            assert kwargs["json"]["parents"] == [base]
            return {"sha": sha}
        if "/git/refs/heads/queflow/" in path and method == "PATCH":
            assert kwargs["json"] == {"sha": sha, "force": False}
            head = sha
            return {"object": {"sha": sha}}
        if path.endswith("/pulls") and method == "GET":
            return []
        if path.endswith("/pulls") and method == "POST":
            pr_writes.append(kwargs["json"])
            assert head == sha and kwargs["json"]["draft"] is True
            if len(pr_writes) == 1:
                raise github.GitHubResponseError(
                    httpx.Response(503, request=httpx.Request("POST", url))
                )
            return {"number": 17, "user": {"login": "teammate"}}
        raise AssertionError((method, url))

    async def model(*, context, max_tokens=1700, json_result=False, **kwargs):
        if max_tokens == 16:
            return "OK"
        data = json.loads(context)
        assert data["github_files"] == {"report.py": "range_days = 7\n"}
        assert json_result
        if "draft_to_review" in data:
            assert data["draft_to_review"]["files"][0]["content"] == "range_days = 14\n"
            return '{"verdict":"ready","findings":"The range was updated.","evidence":[]}'
        return '{"summary":"Update the range.","files":[{"path":"report.py","content":"range_days = 14\\n"}]}'

    monkeypatch.setattr(github, "request", transport)
    monkeypatch.setattr(model_provider, "complete", model)
    owner = await _signup(client)
    await activate_github(owner)
    _, agent, task_id, _, _ = await _bootstrap_agent_task(client, owner)
    task_path = f"/tasks/{task_id}"
    assert (await client.patch(task_path, headers=owner, json={"assignee_id": None})).status_code == 200
    assert (await client.put("/ai/connection", headers=owner, json={"api_key": "test-key"})).status_code == 200
    profiles = [
        (await client.post("/ai/profiles", headers=owner, json={"name": name, "instructions": "Check the range."})).json()
        for name in ("Developer", "Reviewer")
    ]
    challenge = (await client.post("/github/device", headers=owner)).json()["challenge"]
    assert (await client.post("/github/device/poll", headers=owner, json={"challenge": challenge})).status_code == 200
    branch = (await client.post(
        task_path + "/github/branches", headers=owner, json={"repository": "demo/reports"}
    )).json()
    workflow = f"/ai/tasks/{task_id}"
    request = {
        "worker_id": profiles[0]["id"], "reviewer_id": profiles[1]["id"],
        "github": {"branch_id": branch["id"], "paths": ["../report.py"]},
    }
    bad_path = await client.post(workflow + "/start", headers=owner, json=request)
    assert bad_path.status_code == 422 and bad_path.json()["detail"] == "github_invalid_file"
    request["github"]["paths"] = ["report.py"]
    run = await client.post(workflow + "/start", headers=owner, json=request)
    assert run.status_code == 201
    assert await ai_workflows.process_next(session_factory)
    assert await ai_workflows.process_next(session_factory)
    attempt = (await client.get(workflow, headers=owner)).json()["attempts"][0]
    assert attempt["state"] == "approval"
    assert attempt["review"]["verdict"] == "ready"
    assert "-range_days = 7\n+range_days = 14\n" in attempt["github"]["files"][0]["diff"]
    assert not commit_writes and not pr_writes
    decision = {"attempt_id": attempt["id"], "decision": "approve"}
    assert (await client.post(workflow + "/decision", headers=agent, json=decision)).status_code == 401
    first = await client.post(workflow + "/decision", headers=owner, json=decision)
    assert first.status_code == 502 and head == sha
    assert (await client.get(task_path, headers=owner)).json()["status"] == "awaiting_review"
    approved = await client.post(workflow + "/decision", headers=owner, json=decision)
    assert approved.status_code == 200 and approved.json()["attempts"][0]["state"] == "approved"
    assert (await client.get(task_path, headers=owner)).json()["status"] == "done"
    published = (await client.get(task_path + "/github", headers=owner)).json()[0]
    assert published["pull_number"] == 17 and published["pull_author"] == "teammate"
    assert len(commit_writes) == 1 and len(pr_writes) == 2
