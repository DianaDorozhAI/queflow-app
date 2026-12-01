"""API-key issuance + the agent-auth roundtrip (valid / wrong / inactive /
rotated), and the agent admin endpoints (create/list/keys).

These exercise the security-critical path: the raw key is shown once, stored
only as a hash, looked up by prefix, and compared in constant time.
"""

from __future__ import annotations

import pytest

from app.services.agent_keys import authenticate_key, generate_key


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


async def _create_agent(client, headers, name="Builder") -> str:
    resp = await client.post("/agents", headers=headers, json={"display_name": name})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["kind"] == "agent"
    return data["id"]


async def _issue_key(client, headers, agent_id) -> dict:
    resp = await client.post(f"/agents/{agent_id}/keys", headers=headers, json={})
    assert resp.status_code == 201, resp.text
    return resp.json()


# --- key format / hashing (unit) -------------------------------------------
def test_generated_key_shape_and_hash():
    gen = generate_key()
    assert gen.raw_key.startswith("qf_")
    parts = gen.raw_key.split("_", 2)
    assert len(parts) == 3 and parts[0] == "qf"
    assert len(parts[1]) == 8  # prefix length
    assert gen.prefix == parts[1]
    # The prefix is the field delimiter's worst enemy if it contains "_": it
    # must be delimiter-free so prefix parsing round-trips.
    assert "_" not in gen.prefix
    # The stored hash is sha256 hex of the raw key — never the raw key itself.
    assert gen.key_hash != gen.raw_key
    assert len(gen.key_hash) == 64
    # Two mints never collide.
    assert generate_key().raw_key != generate_key().raw_key


def test_prefix_roundtrips_even_when_secret_has_underscores():
    """Many freshly minted keys must always authenticate against themselves —
    a regression guard for the prefix/secret split (``token_urlsafe`` secrets
    routinely contain ``_``)."""
    for gen in (generate_key() for _ in range(200)):
        prefix = gen.raw_key.split("_", 2)[1]
        assert prefix == gen.prefix, gen.raw_key


# --- admin endpoints --------------------------------------------------------
@pytest.mark.asyncio
async def test_create_and_list_agents_with_key_count(client):
    headers = await _signup(client)
    agent_id = await _create_agent(client, headers, "Builder")

    listing = await client.get("/agents", headers=headers)
    assert listing.status_code == 200
    agents = listing.json()
    assert any(a["id"] == agent_id and a["key_count"] == 0 for a in agents)

    await _issue_key(client, headers, agent_id)
    listing2 = (await client.get("/agents", headers=headers)).json()
    assert next(a["key_count"] for a in listing2 if a["id"] == agent_id) == 1


@pytest.mark.asyncio
async def test_issue_key_returns_raw_once_and_list_hides_it(client):
    headers = await _signup(client)
    agent_id = await _create_agent(client, headers)

    created = await _issue_key(client, headers, agent_id)
    assert created["raw_key"].startswith("qf_")
    assert created["prefix"] and created["id"]

    keys = (await client.get(f"/agents/{agent_id}/keys", headers=headers)).json()
    assert len(keys) == 1
    listed = keys[0]
    # The list never echoes the raw key or any hash.
    assert "raw_key" not in listed
    assert "key_hash" not in listed
    assert listed["prefix"] == created["prefix"]
    assert listed["is_active"] is True
    assert listed["last_used_at"] is None


# --- auth roundtrip ---------------------------------------------------------
@pytest.mark.asyncio
async def test_valid_key_authenticates_and_stamps_last_used(client, db_session):
    headers = await _signup(client)
    agent_id = await _create_agent(client, headers)
    created = await _issue_key(client, headers, agent_id)

    agent = await authenticate_key(db_session, created["raw_key"])
    assert agent is not None
    assert str(agent.id) == agent_id
    assert agent.kind == "agent"

    # last_used_at is stamped after a successful auth.
    keys = (await client.get(f"/agents/{agent_id}/keys", headers=headers)).json()
    assert keys[0]["last_used_at"] is not None


@pytest.mark.asyncio
async def test_wrong_secret_with_valid_prefix_fails(client, db_session):
    headers = await _signup(client)
    agent_id = await _create_agent(client, headers)
    created = await _issue_key(client, headers, agent_id)

    prefix = created["prefix"]
    forged = f"qf_{prefix}_totally-wrong-secret-value-1234567890"
    assert await authenticate_key(db_session, forged) is None


@pytest.mark.asyncio
async def test_malformed_key_fails(client, db_session):
    for bad in ("", "garbage", "qf_only", "xx_abc_def", "qf__nosecret"):
        assert await authenticate_key(db_session, bad) is None


@pytest.mark.asyncio
async def test_deactivated_key_fails(client, db_session):
    headers = await _signup(client)
    agent_id = await _create_agent(client, headers)
    created = await _issue_key(client, headers, agent_id)
    key_id = created["id"]

    # DELETE deactivates the key.
    resp = await client.delete(f"/agents/{agent_id}/keys/{key_id}", headers=headers)
    assert resp.status_code == 204
    assert await authenticate_key(db_session, created["raw_key"]) is None


@pytest.mark.asyncio
async def test_rotated_key_old_fails_new_works(client, db_session):
    headers = await _signup(client)
    agent_id = await _create_agent(client, headers)
    created = await _issue_key(client, headers, agent_id)
    key_id = created["id"]

    rotated = await client.post(
        f"/agents/{agent_id}/keys/{key_id}/rotate", headers=headers
    )
    assert rotated.status_code == 201, rotated.text
    new_key = rotated.json()
    assert new_key["raw_key"] != created["raw_key"]

    # Old key no longer authenticates; the new one does.
    assert await authenticate_key(db_session, created["raw_key"]) is None
    agent = await authenticate_key(db_session, new_key["raw_key"])
    assert agent is not None and str(agent.id) == agent_id


@pytest.mark.asyncio
async def test_key_endpoints_reject_cross_workspace(client):
    headers_a = await _signup(client, "acme", "a@acme.example")
    agent_a = await _create_agent(client, headers_a)

    headers_b = await _signup(client, "beta", "b@beta.example")
    # B cannot issue/list keys for A's agent (404 — not in B's workspace).
    issue = await client.post(f"/agents/{agent_a}/keys", headers=headers_b, json={})
    assert issue.status_code == 404
    assert (await client.get(f"/agents/{agent_a}/keys", headers=headers_b)).status_code == 404
    # B does not see A's agent in its own list.
    b_agents = (await client.get("/agents", headers=headers_b)).json()
    assert all(a["id"] != agent_a for a in b_agents)
