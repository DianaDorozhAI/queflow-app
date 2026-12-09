"""Use the same project rule for changes made under different GitHub identities."""

import base64
import json
from uuid import UUID

import pytest
from cryptography.fernet import Fernet
from test_agent_tasks import _bootstrap_agent_task, _signup

from app.config import settings
from app.models import GitHubConnection, Member
from app.services import github
from app.services.security import create_access_token


@pytest.mark.asyncio
async def test_report_rule_is_project_scoped_and_review_shared(
    client, session_factory, monkeypatch, activate_github,
):
    monkeypatch.setattr(settings, "github_client_id", "synthetic-client-id")
    monkeypatch.setattr(settings, "github_encryption_key", Fernet.generate_key().decode())
    owner = await _signup(client)
    await activate_github(owner)
    outsider = await _signup(client, slug="unrelated", email="owner@unrelated.example")
    _, _, task_id, product_id, _ = await _bootstrap_agent_task(client, owner)
    me = (await client.get("/auth/me", headers=owner)).json()
    workspace = UUID(me["workspace_id"])
    owner_id = UUID(me["id"])
    async with session_factory.begin() as session:
        teammate = Member(workspace_id=workspace, kind="human", display_name="Engineer")
        session.add(teammate)
        await session.flush()
        for github_id, member_id, login in (
            (12, owner_id, "product-lead"), (13, teammate.id, "engineer"),
        ):
            session.add(GitHubConnection(
                member_id=member_id, github_id=github_id, login=login,
                encrypted_token=github.encrypt(login),
            ))
        teammate_id = teammate.id
    engineer = {"Authorization": f"Bearer {create_access_token(
        member_id=teammate_id, workspace_id=workspace,
    )}"}
    path = "reports/daily-sales.json"
    rule = (await client.post(f"/tasks/{task_id}/project-rules", headers=owner, json={
        "text": "Daily sales use the restaurant's reporting day.",
        "check": {"kind": "report_timezone", "path": path, "timezone": "Europe/Moscow"},
    })).json()
    assert rule["check"]["timezone"] == "Europe/Moscow"
    assert (await client.get(f"/products/{product_id}/rules", headers=engineer)).json()[0] == rule
    mode, actor, changed_path = "utc", "product-lead", path
    head = "b" * 40
    reads = []

    async def github_api(token, method, url, **kwargs):
        assert token in ("product-lead", "engineer")
        if url.endswith("/repos/demo/reports"):
            return {"full_name": "demo/reports", "default_branch": "main", "archived": False}
        if url.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "a" * 40}}
        if url.endswith("/git/refs"):
            return {"ref": kwargs["json"]["ref"]}
        assert method == "GET"
        if "/commits/" in url:
            return {"sha": head, "author": {"login": actor}}
        if "/compare/" in url:
            return {"files": [{"filename": changed_path, "status": "modified"}]}
        if "/contents/" in url:
            reads.append((url, kwargs["params"]))
            body = json.dumps({"day_timezone": mode}, indent=2).encode()
            return {"type": "file", "encoding": "base64", "size": len(body),
                    "content": base64.b64encode(body).decode()}
        raise AssertionError((method, url))

    monkeypatch.setattr(github, "api", github_api)
    branches_url = f"/tasks/{task_id}/github"
    branch = (await client.post(
        branches_url + "/branches", headers=owner, json={"repository": "demo/reports"},
    )).json()
    check_url = f"{branches_url}/{branch['id']}/rule-review"
    assert (await client.post(check_url, headers=outsider)).status_code == 404
    checked = await client.post(check_url, headers=engineer)
    assert checked.status_code == 200
    result = checked.json()["rule_review"]
    assert result["status"] == "failed" and result["author"] == "product-lead"
    assert result["findings"][0]["expected_date"] == "2026-12-09"
    assert result["findings"][0]["actual_date"] == "2026-12-08"
    assert result["findings"][0]["rule"]["id"] == rule["id"]
    assert reads == [("/repos/demo/reports/contents/" + path, {"ref": head})]
    assert (await client.get(branches_url, headers=owner)).json()[0]["rule_review"] == result

    mode, actor, head = "restaurant_local", "engineer", "c" * 40
    fixed = (await client.post(check_url, headers=owner)).json()["rule_review"]
    assert fixed["status"] == "passed" and fixed["author"] == "engineer"
    assert fixed["findings"][0]["expected_date"] == fixed["findings"][0]["actual_date"]
    assert (await client.get(branches_url, headers=engineer)).json()[0]["rule_review"] == fixed

    changed_path = "docs/overview.md"
    unrelated = (await client.post(check_url, headers=engineer)).json()["rule_review"]
    assert unrelated["status"] == "not_applicable" and not unrelated["findings"]
    assert len(reads) == 2
