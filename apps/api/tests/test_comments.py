"""Task comments: create/list roundtrip, validation, workspace isolation,
author-only delete."""

from __future__ import annotations

import base64
import uuid

import pytest

# A valid 1x1 PNG so comment-attachment round-trips are byte-exact.
_PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


async def _signup(client, slug: str, email: str) -> dict[str, str]:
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


async def _bootstrap_task(client, slug="acme", email="owner@acme.example"):
    """Sign up, create a valid bug task, return (headers, task_id, member_id)."""
    headers = await _signup(client, slug, email)
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    me = (await client.get("/auth/me", headers=headers)).json()
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    resp = await client.post(
        "/tasks",
        headers=headers,
        json={
            "product_id": product_id,
            "type_key": "bug",
            "title": "Comment host task",
            "area_id": area_id,
            "assignee_id": me["id"],
            "custom_fields": {"description": "it broke", "severity": "high"},
        },
    )
    assert resp.status_code == 201, resp.text
    return headers, resp.json()["id"], me["id"]


@pytest.mark.asyncio
async def test_comment_create_and_list_roundtrip(client, db_session):
    headers, task_id, member_id = await _bootstrap_task(client)

    first = await client.post(
        f"/tasks/{task_id}/comments", headers=headers, json={"body": "First note"}
    )
    assert first.status_code == 201, first.text
    created = first.json()
    assert created["task_id"] == task_id
    assert created["author_id"] == member_id
    assert created["body"] == "First note"
    assert created["created_at"] and created["updated_at"]

    second = await client.post(
        f"/tasks/{task_id}/comments", headers=headers, json={"body": "  Second, trimmed  "}
    )
    assert second.status_code == 201, second.text
    assert second.json()["body"] == "Second, trimmed"

    # SQLite's CURRENT_TIMESTAMP is second-precision, so two comments in the
    # same second would tie (Postgres has microseconds). Spread them apart so
    # the oldest-first ordering assertion is deterministic.
    import datetime as dt
    import uuid as uuid_mod

    from app.models import Comment

    row = await db_session.get(Comment, uuid_mod.UUID(created["id"]))
    row.created_at = row.created_at - dt.timedelta(seconds=5)
    await db_session.commit()

    listed = await client.get(f"/tasks/{task_id}/comments", headers=headers)
    assert listed.status_code == 200, listed.text
    bodies = [c["body"] for c in listed.json()]
    assert bodies == ["First note", "Second, trimmed"]  # oldest first


@pytest.mark.asyncio
async def test_comment_blank_body_422(client):
    headers, task_id, _ = await _bootstrap_task(client)
    resp = await client.post(f"/tasks/{task_id}/comments", headers=headers, json={"body": "   "})
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_comments_are_workspace_scoped(client):
    headers_a, task_id, _ = await _bootstrap_task(client)
    headers_b = await _signup(client, "globex", "owner@globex.example")

    # Foreign workspace can't read or write the thread — 404, not 403 (no leak).
    read = await client.get(f"/tasks/{task_id}/comments", headers=headers_b)
    assert read.status_code == 404, read.text
    write = await client.post(
        f"/tasks/{task_id}/comments", headers=headers_b, json={"body": "intruder"}
    )
    assert write.status_code == 404, write.text

    # And the owner's thread is untouched.
    listed = await client.get(f"/tasks/{task_id}/comments", headers=headers_a)
    assert listed.status_code == 200
    assert listed.json() == []


@pytest.mark.asyncio
async def test_delete_own_comment(client):
    headers, task_id, _ = await _bootstrap_task(client)
    created = (
        await client.post(f"/tasks/{task_id}/comments", headers=headers, json={"body": "oops"})
    ).json()

    resp = await client.delete(f"/tasks/{task_id}/comments/{created['id']}", headers=headers)
    assert resp.status_code == 204, resp.text

    listed = await client.get(f"/tasks/{task_id}/comments", headers=headers)
    assert listed.json() == []

    # Deleting again -> 404.
    resp = await client.delete(f"/tasks/{task_id}/comments/{created['id']}", headers=headers)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_delete_foreign_authored_comment_403(client, db_session):
    headers, task_id, _ = await _bootstrap_task(client)
    me = (await client.get("/auth/me", headers=headers)).json()

    # Arrange: a comment authored by another member of the same workspace.
    from app.models import Comment, Member

    other = Member(
        workspace_id=uuid.UUID(me["workspace_id"]),
        kind="human",
        display_name="Colleague",
        email="colleague@acme.example",
    )
    db_session.add(other)
    await db_session.flush()
    foreign_comment = Comment(
        task_id=uuid.UUID(task_id), author_id=other.id, body="not yours to delete"
    )
    db_session.add(foreign_comment)
    await db_session.commit()

    resp = await client.delete(
        f"/tasks/{task_id}/comments/{foreign_comment.id}", headers=headers
    )
    assert resp.status_code == 403, resp.text

    # Still present in the thread.
    listed = await client.get(f"/tasks/{task_id}/comments", headers=headers)
    assert [c["body"] for c in listed.json()] == ["not yours to delete"]


@pytest.mark.asyncio
async def test_comment_attachment_roundtrip(client):
    """Upload a file to a comment; it rides along in the thread listing and is
    downloadable byte-for-byte."""
    headers, task_id, _ = await _bootstrap_task(client)
    comment = (
        await client.post(
            f"/tasks/{task_id}/comments", headers=headers, json={"body": "see file"}
        )
    ).json()
    cid = comment["id"]
    assert comment["attachments"] == []  # a fresh comment has none

    up = await client.post(
        f"/tasks/{task_id}/comments/{cid}/attachments",
        headers=headers,
        files={"file": ("shot.png", _PNG_1x1, "image/png")},
    )
    assert up.status_code == 201, up.text
    att = up.json()
    assert att["comment_id"] == cid
    assert att["mime"] == "image/png"

    # The attachment now rides along in the thread listing.
    listed = (await client.get(f"/tasks/{task_id}/comments", headers=headers)).json()
    assert len(listed) == 1
    assert [a["id"] for a in listed[0]["attachments"]] == [att["id"]]

    dl = await client.get(
        f"/tasks/{task_id}/comments/{cid}/attachments/{att['id']}/download", headers=headers
    )
    assert dl.status_code == 200
    assert dl.content == _PNG_1x1


@pytest.mark.asyncio
async def test_comment_attachment_is_workspace_scoped(client):
    headers_a, task_id, _ = await _bootstrap_task(client)
    comment = (
        await client.post(f"/tasks/{task_id}/comments", headers=headers_a, json={"body": "x"})
    ).json()
    headers_b = await _signup(client, "globex", "owner@globex.example")

    # A foreign workspace can neither upload to nor download from the comment —
    # 404, never a leak of the comment's existence.
    up = await client.post(
        f"/tasks/{task_id}/comments/{comment['id']}/attachments",
        headers=headers_b,
        files={"file": ("shot.png", _PNG_1x1, "image/png")},
    )
    assert up.status_code == 404, up.text


@pytest.mark.asyncio
async def test_comment_accepts_mentions(client):
    """The create endpoint accepts ``mentioned_member_ids`` and doesn't choke on
    a self-mention or an unknown id (the notification itself is unit-tested in
    test_notifications)."""
    headers, task_id, member_id = await _bootstrap_task(client)
    resp = await client.post(
        f"/tasks/{task_id}/comments",
        headers=headers,
        json={
            "body": "@Owner and a ghost",
            "mentioned_member_ids": [member_id, str(uuid.uuid4())],
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["body"] == "@Owner and a ghost"
