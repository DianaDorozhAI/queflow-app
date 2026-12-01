"""Auth flow: signup -> login -> me, plus error paths and scoping."""

from __future__ import annotations

import pytest

SIGNUP = {
    "workspace_name": "Acme Inc",
    "slug": "acme",
    "email": "owner@acme.example",
    "password": "supersecret1",
    "display_name": "Owner",
}


async def signup(client, **overrides):
    body = {**SIGNUP, **overrides}
    return await client.post("/auth/signup", json=body)


@pytest.mark.asyncio
async def test_signup_creates_workspace_member_and_token(client):
    resp = await signup(client)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["member"]["display_name"] == "Owner"
    assert data["member"]["kind"] == "human"
    assert data["member"]["email"] == SIGNUP["email"]
    assert data["workspace"]["slug"] == "acme"


@pytest.mark.asyncio
async def test_signup_duplicate_slug_conflicts(client):
    assert (await signup(client)).status_code == 201
    resp = await signup(client, email="other@acme.example")
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_login_returns_token_and_me_resolves(client):
    await signup(client)
    login = await client.post(
        "/auth/login", json={"email": SIGNUP["email"], "password": SIGNUP["password"]}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]

    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["email"] == SIGNUP["email"]
    assert body["kind"] == "human"
    assert body["workspace_id"]


@pytest.mark.asyncio
async def test_login_wrong_password_401(client):
    await signup(client)
    resp = await client.post(
        "/auth/login", json={"email": SIGNUP["email"], "password": "wrongpassword"}
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_requires_auth(client):
    resp = await client.get("/auth/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_rejects_garbage_token(client):
    resp = await client.get("/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert resp.status_code == 401
