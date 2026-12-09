"""Sign in through GitHub without granting repository access to the Queflow session."""

import pytest
from cryptography.fernet import Fernet
from test_agent_tasks import _signup

from app.config import settings
from app.services import github


@pytest.mark.asyncio
async def test_github_signin_choice_and_separate_publishing_credentials(client, monkeypatch, activate_github):
    monkeypatch.setattr(settings, "github_client_id", "synthetic-client-id")
    monkeypatch.setattr(settings, "github_encryption_key", Fernet.generate_key().decode())

    async def transport(method, url, **kwargs):
        if url.endswith("/device/code"):
            return {"device_code": "provider-secret", "user_code": "TEST-CODE", "expires_in": 900}
        if url.endswith("/oauth/access_token"):
            return {"access_token": "private-token", "expires_in": 28800}
        if url.endswith("/user"):
            return {"id": 1234, "login": "teammate"}
        raise AssertionError((method, url))

    monkeypatch.setattr(github, "request", transport)
    owner = await _signup(client)
    await activate_github(owner)
    signin_url = "/auth/github/device"
    sign_device = (await client.post(signin_url)).json()
    attach_device = (await client.post("/github/device", headers=owner)).json()
    attach_body = {"challenge": attach_device["challenge"]}
    wrong = await client.post(f"{signin_url}/poll", json=attach_body)
    assert wrong.status_code == 409
    wrong = await client.post(
        "/github/device/poll", headers=owner, json={"challenge": sign_device["challenge"]}
    )
    assert wrong.status_code == 409

    first = await client.post(f"{signin_url}/poll", json={"challenge": sign_device["challenge"]})
    proof = first.json()
    assert proof["workspaces"] == [] and proof["can_create"]
    assert "private-token" not in first.text
    first_signup = await client.post("/auth/github/complete", json={
        "proof": proof["proof"], "action": "create"
    })
    assert first_signup.status_code == 200, first_signup.text
    fresh = {"Authorization": f"Bearer {first_signup.json()['access_token']}"}
    assert (await client.get("/github/connection", headers=fresh)).json()["login"] is None
    replay = await client.post("/auth/github/complete", json={
        "proof": proof["proof"], "action": "create"
    })
    assert replay.status_code == 409

    linked = await client.post("/github/device/poll", headers=owner, json=attach_body)
    assert linked.json()["login"] == "teammate"
    assert (await client.delete("/github/connection", headers=owner)).status_code == 204
    new_device = (await client.post(signin_url)).json()
    result = (await client.post(
        f"{signin_url}/poll", json={"challenge": new_device["challenge"]}
    )).json()
    assert len(result["workspaces"]) == 2 and not result["can_create"]
    user = (await client.get("/auth/me", headers=owner)).json()
    session = (await client.post("/auth/github/complete", json={
        "proof": result["proof"], "action": "sign_in", "workspace_id": user["workspace_id"],
    })).json()
    restored = {"Authorization": f"Bearer {session['access_token']}"}
    assert (await client.get("/auth/me", headers=restored)).json()["id"] == user["id"]
    assert (await client.get("/github/connection", headers=restored)).json()["login"] is None
