"""Attachment upload / list / download — human (JWT) and agent (API key) paths,
plus the type/size/empty guards and workspace+assignee scoping.

Runs on the same in-memory SQLite recipe as the rest of the suite; the
``attachment`` table now compiles there (portable ``CASE WHEN`` CHECK). Blobs go
to a throwaway temp dir set by the autouse ``_configure_settings`` fixture.
"""

from __future__ import annotations

import base64

import pytest

# A valid 1x1 PNG, so this is a genuine image byte-for-byte round-trip.
_PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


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


async def _leaf_area_id(client, headers, product_id) -> str:
    node = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()[0]
    while node.get("children"):
        node = node["children"][0]
    return node["id"]


async def _create_task(client, headers, *, assignee_id=None) -> str:
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    area_id = await _leaf_area_id(client, headers, product_id)
    body = {
        "product_id": product_id,
        "type_key": "feature",
        "title": "Add CSV export",
        "area_id": area_id,
        "custom_fields": {"what": "export to CSV"},
    }
    if assignee_id is not None:
        body["assignee_id"] = assignee_id
    resp = await client.post("/tasks", headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _make_agent(client, headers, name="Builder") -> tuple[str, str]:
    agent = (await client.post("/agents", headers=headers, json={"display_name": name})).json()
    key = (await client.post(f"/agents/{agent['id']}/keys", headers=headers, json={})).json()[
        "raw_key"
    ]
    return agent["id"], key


@pytest.mark.asyncio
async def test_upload_list_download_roundtrip(client):
    headers = await _signup(client)
    tid = await _create_task(client, headers)

    up = await client.post(
        f"/tasks/{tid}/attachments",
        headers=headers,
        files={"file": ("shot.png", _PNG_1x1, "image/png")},
    )
    assert up.status_code == 201, up.text
    att = up.json()
    assert att["filename"] == "shot.png"
    assert att["mime"] == "image/png"
    assert att["size_bytes"] == len(_PNG_1x1)

    listed = (await client.get(f"/tasks/{tid}/attachments", headers=headers)).json()
    assert [a["id"] for a in listed] == [att["id"]]

    dl = await client.get(f"/tasks/{tid}/attachments/{att['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("image/png")
    assert dl.content == _PNG_1x1


@pytest.mark.asyncio
async def test_mime_resolved_from_extension_when_declared_type_is_generic(client):
    """A browser may send ``application/octet-stream``; we fall back to the
    extension and store the real image type."""
    headers = await _signup(client)
    tid = await _create_task(client, headers)
    up = await client.post(
        f"/tasks/{tid}/attachments",
        headers=headers,
        files={"file": ("diagram.png", _PNG_1x1, "application/octet-stream")},
    )
    assert up.status_code == 201, up.text
    assert up.json()["mime"] == "image/png"


@pytest.mark.asyncio
async def test_reject_unsupported_type(client):
    headers = await _signup(client)
    tid = await _create_task(client, headers)
    resp = await client.post(
        f"/tasks/{tid}/attachments",
        headers=headers,
        files={"file": ("evil.exe", b"MZ\x90\x00", "application/x-msdownload")},
    )
    assert resp.status_code == 415, resp.text


@pytest.mark.asyncio
async def test_reject_oversize(client, monkeypatch):
    from app.services import attachments as attachments_svc

    monkeypatch.setattr(attachments_svc, "max_bytes", lambda: 4)
    headers = await _signup(client)
    tid = await _create_task(client, headers)
    resp = await client.post(
        f"/tasks/{tid}/attachments",
        headers=headers,
        files={"file": ("big.png", _PNG_1x1, "image/png")},  # > 4 bytes
    )
    assert resp.status_code == 413, resp.text


@pytest.mark.asyncio
async def test_reject_empty_file(client):
    headers = await _signup(client)
    tid = await _create_task(client, headers)
    resp = await client.post(
        f"/tasks/{tid}/attachments",
        headers=headers,
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_cross_workspace_cannot_attach_or_list(client):
    headers_a = await _signup(client, "acme", "a@acme.example")
    tid = await _create_task(client, headers_a)

    headers_b = await _signup(client, "beta", "b@beta.example")
    up = await client.post(
        f"/tasks/{tid}/attachments",
        headers=headers_b,
        files={"file": ("shot.png", _PNG_1x1, "image/png")},
    )
    assert up.status_code == 404
    ls = await client.get(f"/tasks/{tid}/attachments", headers=headers_b)
    assert ls.status_code == 404


@pytest.mark.asyncio
async def test_agent_reads_attachment_on_assigned_task(client):
    headers = await _signup(client)
    agent_id, key = await _make_agent(client, headers)
    tid = await _create_task(client, headers, assignee_id=agent_id)
    att = (
        await client.post(
            f"/tasks/{tid}/attachments",
            headers=headers,
            files={"file": ("shot.png", _PNG_1x1, "image/png")},
        )
    ).json()

    akey = {"X-API-Key": key}
    listed = await client.get(f"/agent/tasks/{tid}/attachments", headers=akey)
    assert listed.status_code == 200
    assert [a["id"] for a in listed.json()] == [att["id"]]

    dl = await client.get(f"/agent/tasks/{tid}/attachments/{att['id']}/download", headers=akey)
    assert dl.status_code == 200
    assert dl.content == _PNG_1x1


@pytest.mark.asyncio
async def test_agent_denied_attachment_on_unassigned_task(client):
    headers = await _signup(client)
    agent_a, _ = await _make_agent(client, headers, "A")
    tid = await _create_task(client, headers, assignee_id=agent_a)
    await client.post(
        f"/tasks/{tid}/attachments",
        headers=headers,
        files={"file": ("shot.png", _PNG_1x1, "image/png")},
    )
    _, key_b = await _make_agent(client, headers, "B")
    resp = await client.get(f"/agent/tasks/{tid}/attachments", headers={"X-API-Key": key_b})
    assert resp.status_code in (403, 404)
