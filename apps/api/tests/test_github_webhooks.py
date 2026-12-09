"""Verify signed GitHub actions, their idempotency, and a shared task history."""

import hmac
import json
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from test_agent_tasks import _bootstrap_agent_task, _signup

from app.config import settings
from app.models import TaskGitHubBranch
from app.services import github_rule_deliveries, report_rule_check


@pytest.mark.asyncio
async def test_opened_and_synchronize_queue_independent_checks(
    client, session_factory, monkeypatch, activate_github,
):
    secret = "sample-signing-secret"
    monkeypatch.setattr(settings, "github_webhook_secret", SecretStr(secret))
    monkeypatch.setattr(settings, "github_webhook_read_token", SecretStr("sample-read-token"))
    monkeypatch.setattr(settings, "github_webhook_repository", "demo/reports")
    owner = await _signup(client)
    await activate_github(owner)
    outsider = await _signup(client, slug="unrelated", email="owner@unrelated.example")
    _, _, task_id, _, _ = await _bootstrap_agent_task(client, owner)
    async with session_factory.begin() as session:
        branch = TaskGitHubBranch(
            task_id=UUID(task_id), repository="demo/reports", base="main",
            branch="queflow/test", created_by="product-lead",
        )
        session.add(branch)

    calls = []

    async def verify(token, repository, base, head, rules, checked_at):
        assert token == "sample-read-token" and repository == "demo/reports"
        assert base == "a" * 40 and not rules
        calls.append(head)
        return report_rule_check.BranchRuleReview(
            status="failed" if head.startswith("b") else "passed", head=head,
            author="product-lead", checked_at=checked_at, findings=[],
        )

    monkeypatch.setattr(report_rule_check, "review", verify)
    repo = {"full_name": "demo/reports"}

    async def send(action, head, delivery, *, branch="queflow/test", signed=True):
        payload = {
            "action": action, "number": 17, "repository": repo,
            "pull_request": {
                "head": {"ref": branch, "repo": repo, "sha": head},
                "base": {"ref": "main", "repo": repo, "sha": "a" * 40},
                "user": {"login": "product-lead"},
                "updated_at": "2026-12-08T10:01:00Z" if action == "opened"
                else "2026-12-08T10:02:00Z",
            },
        }
        body = json.dumps(payload).encode()
        signature = "sha256=" + hmac.digest(secret.encode(), body, "sha256").hex()
        return await client.post("/github/webhooks", content=body, headers={
            "X-GitHub-Event": "pull_request", "X-GitHub-Delivery": str(delivery),
            "X-Hub-Signature-256": signature if signed else "sha256=invalid",
        })

    first, second = "b" * 40, "c" * 40
    delivery = uuid4()
    assert (await send("opened", first, delivery, signed=False)).status_code == 403
    assert (await send("opened", first, uuid4(), branch="other")).status_code == 204
    assert (await send("opened", first, delivery)).status_code == 202
    assert (await send("opened", first, delivery)).status_code == 202
    assert await github_rule_deliveries.process_next(session_factory)
    assert not await github_rule_deliveries.process_next(session_factory)
    assert (await send("synchronize", second, uuid4())).status_code == 202
    assert await github_rule_deliveries.process_next(session_factory)
    assert calls == [first, second]

    url = f"/tasks/{task_id}/github"
    assert (await client.get(url, headers=outsider)).status_code == 404
    linked = (await client.get(url, headers=owner)).json()[0]
    assert linked["pull_number"] == 17 and linked["pull_author"] == "product-lead"
    assert [
        (item["action"], item["head"], item["review"]["status"])
        for item in linked["rule_deliveries"]
    ] == [("synchronize", second, "passed"), ("opened", first, "failed")]
