"""Voice notes: audio attachments are now allowed on a thread message (comment).

The comment-attachment plumbing already existed; this covers the newly-allowed
audio MIME types (a voice note recorded in the browser uploads as audio/webm).
"""

from __future__ import annotations

import pytest

# Opaque "audio" bytes — the API validates the declared type + size, not the
# container structure, so a real webm header isn't needed.
_AUDIO = b"\x1aE\xdf\xa3" + b"\x00" * 40


async def _signup(client, slug="acme", email="owner@acme.example") -> dict[str, str]:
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


async def _task_and_comment(client, headers):
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    me = (await client.get("/auth/me", headers=headers)).json()
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    task_id = (
        await client.post(
            "/tasks",
            headers=headers,
            json={
                "product_id": product_id,
                "type_key": "bug",
                "title": "Voice host",
                "area_id": area_id,
                "assignee_id": me["id"],
                "custom_fields": {"description": "x", "severity": "high"},
            },
        )
    ).json()["id"]
    cid = (
        await client.post(
            f"/tasks/{task_id}/comments", headers=headers, json={"body": "listen"}
        )
    ).json()["id"]
    return task_id, cid


@pytest.mark.asyncio
async def test_audio_note_allowed_on_comment(client):
    headers = await _signup(client)
    task_id, cid = await _task_and_comment(client, headers)

    up = await client.post(
        f"/tasks/{task_id}/comments/{cid}/attachments",
        headers=headers,
        files={"file": ("voice.webm", _AUDIO, "audio/webm")},
    )
    assert up.status_code == 201, up.text  # audio was previously 415
    assert up.json()["mime"] == "audio/webm"

    dl = await client.get(
        f"/tasks/{task_id}/comments/{cid}/attachments/{up.json()['id']}/download",
        headers=headers,
    )
    assert dl.status_code == 200
    assert dl.content == _AUDIO
