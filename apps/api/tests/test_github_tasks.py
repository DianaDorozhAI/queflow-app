"""Check the real app routes with a simulated GitHub transport."""
import httpx
import pytest
from cryptography.fernet import Fernet
from test_agent_tasks import _bootstrap_agent_task, _signup

from app.config import settings
from app.services import github


@pytest.mark.asyncio
async def test_member_connects_github_and_preserves_task_branch_and_draft_pr(client, monkeypatch, activate_github):
    monkeypatch.setattr(settings, "github_client_id", "synthetic-client-id")
    monkeypatch.setattr(settings, "github_encryption_key", Fernet.generate_key().decode())
    calls = []
    opened = False

    async def transport(method, url, **kwargs):
        nonlocal opened
        calls.append((method, url, kwargs))
        if url.endswith("/device/code"):
            return {"device_code": "provider-secret", "user_code": "TEST-CODE", "expires_in": 900}
        if url.endswith("/oauth/access_token"):
            return {"access_token": "github-private-token", "expires_in": 28800}
        assert kwargs["headers"]["Authorization"] == "Bearer github-private-token"
        if url.endswith("/user"):
            return {"id": 1234, "login": "teammate"}
        if url.endswith("/user/installations"):
            return {"installations": [{"id": 1}]}
        if url.endswith("/user/installations/1/repositories"):
            return {"repositories": [{
                "id": 2, "full_name": "demo/reports", "default_branch": "main", "archived": False
            }]}
        if url.endswith("/repos/demo/reports"):
            return {"full_name": "demo/reports", "default_branch": "main", "archived": False}
        if url.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "a" * 40}}
        if url.endswith("/git/refs"):
            assert method == "POST"
            return {"ref": kwargs["json"]["ref"]}
        if url.endswith("/pulls") and method == "GET":
            return []
        if url.endswith("/pulls") and method == "POST":
            assert kwargs["json"]["draft"] is True
            if not opened:
                response = httpx.Response(422, request=httpx.Request("POST", url))
                opened = True
                raise github.GitHubResponseError(response)
            return {"number": 17, "user": {"login": "teammate"}}
        raise AssertionError((method, url))

    monkeypatch.setattr(github, "request", transport)
    owner = await _signup(client)
    stranger = await _signup(client, slug="unrelated", email="owner@unrelated.example")
    await activate_github(owner)
    await activate_github(stranger, "owner@unrelated.example")
    _, _, task_id, _, _ = await _bootstrap_agent_task(client, owner)
    route = f"/tasks/{task_id}/github"
    assert (await client.get(route, headers=stranger)).status_code == 404
    assert (await client.post(
        f"{route}/branches", headers=owner, json={"repository": "demo/reports"}
    )).status_code == 409

    challenge = (await client.post("/github/device", headers=owner)).json()
    assert "provider-secret" not in str(challenge)
    poll = {"challenge": challenge["challenge"]}
    denied = await client.post("/github/device/poll", headers=stranger, json=poll)
    assert denied.status_code == 409
    connected = await client.post("/github/device/poll", headers=owner, json=poll)
    assert connected.json()["login"] == "teammate"
    assert "github-private-token" not in connected.text
    repos = await client.get("/github/repositories", headers=owner)
    assert repos.json() == [{"full_name": "demo/reports", "default_branch": "main"}]

    body = {"repository": "demo/reports"}
    branch = (await client.post(f"{route}/branches", headers=owner, json=body)).json()
    repeated = await client.post(f"{route}/branches", headers=owner, json=body)
    assert repeated.json()["id"] == branch["id"]
    assert sum(url.endswith("/git/refs") for _, url, _ in calls) == 1
    assert branch["created_by"] == "teammate"
    pull_route = f"{route}/{branch['id']}/pull"
    needs_commits = await client.post(pull_route, headers=owner)
    assert needs_commits.json()["detail"] == "github_pull_requires_commits"
    created = await client.post(pull_route, headers=owner)
    assert created.json()["pull_number"] == 17
    assert (await client.post(pull_route, headers=owner)).json() == created.json()
    assert sum(method == "POST" and url.endswith("/pulls") for method, url, _ in calls) == 2

    assert (await client.delete("/github/connection", headers=owner)).status_code == 204
    assert (await client.get("/github/connection", headers=owner)).json()["login"] is None
    assert (await client.get(route, headers=owner)).json()[0]["pull_number"] == 17
