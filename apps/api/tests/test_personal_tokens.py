"""Personal access tokens: issue, authenticate to the full human API, list,
revoke, and the boundary vs agent keys."""

from __future__ import annotations

import pytest


async def _signup(client, slug="acme", email="owner@acme.example") -> dict:
    resp = await client.post(
        "/auth/signup",
        json={
            "workspace_name": f"WS {slug}",
            "slug": slug,
            "email": email,
            "password": "supersecret1",
            "display_name": "Owner",
        },
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.asyncio
async def test_issue_pat_authenticates_full_human_api(client):
    headers = await _signup(client)
    me = (await client.get("/auth/me", headers=headers)).json()

    issued = await client.post("/me/tokens", headers=headers, json={"name": "claude"})
    assert issued.status_code == 201, issued.text
    body = issued.json()
    raw = body["raw_token"]
    assert raw.startswith("qfpat_")
    assert body["prefix"] and body["name"] == "claude"

    # The PAT authenticates to the full human API with no login JWT.
    pat_headers = {"X-Auth-Token": raw}
    who = await client.get("/auth/me", headers=pat_headers)
    assert who.status_code == 200, who.text
    assert who.json()["id"] == me["id"]

    # …and can do real admin work — create a task (a JWT-only endpoint), with the
    # reporter resolved to the token's member.
    product_id = (await client.get("/products", headers=pat_headers)).json()[0]["id"]
    areas = (await client.get(f"/products/{product_id}/areas", headers=pat_headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    created = await client.post(
        "/tasks",
        headers=pat_headers,
        json={
            "product_id": product_id,
            "type_key": "feature",
            "title": "via PAT",
            "area_id": area_id,
            "custom_fields": {"what": "works"},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["reporter_id"] == me["id"]


@pytest.mark.asyncio
async def test_pat_listed_then_revoked_stops_working(client):
    headers = await _signup(client)
    raw = (await client.post("/me/tokens", headers=headers, json={})).json()["raw_token"]

    listed = (await client.get("/me/tokens", headers=headers)).json()
    assert len(listed) == 1
    assert listed[0]["is_active"] is True
    assert "raw_token" not in listed[0]  # never re-exposed
    pat_id = listed[0]["id"]

    # Works before revoke…
    assert (await client.get("/auth/me", headers={"X-Auth-Token": raw})).status_code == 200

    dele = await client.delete(f"/me/tokens/{pat_id}", headers=headers)
    assert dele.status_code == 204, dele.text

    # …401 after.
    assert (await client.get("/auth/me", headers={"X-Auth-Token": raw})).status_code == 401


@pytest.mark.asyncio
async def test_bogus_pat_rejected(client):
    resp = await client.get(
        "/auth/me", headers={"X-Auth-Token": "qfpat_deadbeef_notarealsecret"}
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_agent_key_is_not_accepted_as_pat(client):
    """An agent key (``qf_...``) must NOT authenticate to the human API — that
    scheme is routed to the JWT path and rejected, keeping the two distinct."""
    headers = await _signup(client)
    agent = (
        await client.post("/agents", headers=headers, json={"display_name": "Bot"})
    ).json()
    raw_key = (
        await client.post(f"/agents/{agent['id']}/keys", headers=headers, json={})
    ).json()["raw_key"]
    assert raw_key.startswith("qf_") and not raw_key.startswith("qfpat_")

    resp = await client.get("/auth/me", headers={"X-Auth-Token": raw_key})
    assert resp.status_code == 401
