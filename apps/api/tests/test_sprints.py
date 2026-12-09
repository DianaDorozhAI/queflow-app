"""Sprint CRUD, the single-active invariant, closing with carry-over, burndown.

The burndown assertions are the point of this file: the curve is reconstructed
from the task journal, and it has to stay honest about unestimated work (never
counted as zero hours) and about the future (never drawn).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest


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


async def _bootstrap(client, slug="acme", email="owner@acme.example"):
    headers = await _signup(client, slug, email)
    product_id = (await client.get("/products", headers=headers)).json()[0]["id"]
    areas = (await client.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]
    return headers, product_id, area_id


async def _make_sprint(client, headers, product_id, **over):
    payload = {
        "product_id": product_id,
        "name": over.pop("name", "S-1"),
        "starts_on": over.pop("starts_on", "2026-09-01"),
        "ends_on": over.pop("ends_on", "2026-09-14"),
        **over,
    }
    return await client.post("/sprints", headers=headers, json=payload)


async def _make_task(client, headers, product_id, area_id, **over):
    payload = {
        "product_id": product_id,
        "type_key": "feature",
        "title": over.pop("title", "Task"),
        "area_id": area_id,
        "custom_fields": {"what": "something"},
        **over,
    }
    return await client.post("/tasks", headers=headers, json=payload)


# ---------------------------------------------------------------------------
# CRUD + validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_and_list_sprint(client):
    headers, product_id, _ = await _bootstrap(client)
    resp = await _make_sprint(
        client, headers, product_id, name="S-31", goal="Ship the roadmap", capacity_hours="32.00"
    )
    assert resp.status_code == 201, resp.text
    sprint = resp.json()
    assert sprint["name"] == "S-31"
    assert sprint["state"] == "planned"
    assert sprint["goal"] == "Ship the roadmap"
    # Stats ride along so the panel renders without a second request.
    assert sprint["stats"] == {
        "tasks": 0,
        "done": 0,
        "estimated_hours": "0.00",
        "done_hours": "0.00",
        "unestimated": 0,
    }

    listed = (await client.get(f"/sprints?product_id={product_id}", headers=headers)).json()
    assert [s["id"] for s in listed] == [sprint["id"]]


@pytest.mark.asyncio
async def test_capacity_absent_stays_null(client):
    """No capacity means "not set" — never 0, which would read as an overloaded
    sprint the moment a single task is planned into it."""
    headers, product_id, _ = await _bootstrap(client)
    sprint = (await _make_sprint(client, headers, product_id)).json()
    assert sprint["capacity_hours"] is None


@pytest.mark.asyncio
async def test_end_before_start_rejected(client):
    headers, product_id, _ = await _bootstrap(client)
    resp = await _make_sprint(
        client, headers, product_id, starts_on="2026-09-10", ends_on="2026-09-01"
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_patch_moving_start_past_existing_end_rejected(client):
    """Only half the window is sent, so the check has to consider the result —
    not just the field that arrived."""
    headers, product_id, _ = await _bootstrap(client)
    sprint = (await _make_sprint(client, headers, product_id)).json()
    resp = await client.patch(
        f"/sprints/{sprint['id']}", headers=headers, json={"starts_on": "2026-10-01"}
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_invalid_state_rejected(client):
    headers, product_id, _ = await _bootstrap(client)
    resp = await _make_sprint(client, headers, product_id, state="running")
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_only_one_active_sprint_per_product(client):
    headers, product_id, _ = await _bootstrap(client)
    first = (
        await _make_sprint(client, headers, product_id, name="S-31", state="active")
    ).json()

    second = await _make_sprint(
        client,
        headers,
        product_id,
        name="S-32",
        starts_on="2026-09-15",
        ends_on="2026-09-28",
        state="active",
    )
    assert second.status_code == 409, second.text
    assert "S-31" in second.json()["detail"]

    # Same refusal when activating an existing planned sprint.
    planned = (
        await _make_sprint(
            client,
            headers,
            product_id,
            name="S-33",
            starts_on="2026-09-15",
            ends_on="2026-09-28",
        )
    ).json()
    resp = await client.patch(
        f"/sprints/{planned['id']}", headers=headers, json={"state": "active"}
    )
    assert resp.status_code == 409, resp.text

    # Closing the first frees the slot.
    await client.post(f"/sprints/{first['id']}/close", headers=headers, json={})
    resp = await client.patch(
        f"/sprints/{planned['id']}", headers=headers, json={"state": "active"}
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_foreign_sprint_is_404(client):
    """A sprint from another workspace is indistinguishable from a missing one."""
    headers_a, product_a, _ = await _bootstrap(client)
    headers_b, _, _ = await _bootstrap(client, slug="other", email="owner@other.example")
    sprint = (await _make_sprint(client, headers_a, product_a)).json()

    resp = await client.get(f"/sprints/{sprint['id']}", headers=headers_b)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_task_cannot_join_another_products_sprint(client):
    headers_a, product_a, area_a = await _bootstrap(client)
    headers_b, product_b, _ = await _bootstrap(client, slug="other", email="owner@other.example")
    foreign = (await _make_sprint(client, headers_b, product_b)).json()

    resp = await _make_task(
        client, headers_a, product_a, area_a, title="Cross", sprint_id=foreign["id"]
    )
    # Foreign workspace -> 404 (no existence leak), never a silent attach.
    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# Task planning fields
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_task_carries_planning_fields(client):
    headers, product_id, area_id = await _bootstrap(client)
    sprint = (await _make_sprint(client, headers, product_id)).json()

    created = await _make_task(
        client,
        headers,
        product_id,
        area_id,
        title="Planned",
        sprint_id=sprint["id"],
        start_date="2026-09-02",
        due_date="2026-09-05",
        estimate_hours="6.50",
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["sprint_id"] == sprint["id"]
    assert task["start_date"] == "2026-09-02"
    assert task["estimate_hours"] == "6.50"

    listed = (
        await client.get(f"/tasks?sprint_id={sprint['id']}", headers=headers)
    ).json()
    assert [t["id"] for t in listed] == [task["id"]]

    # Unplanned tasks are reachable as the backlog.
    await _make_task(client, headers, product_id, area_id, title="Loose")
    backlog = (await client.get("/tasks?no_sprint=true", headers=headers)).json()
    assert [t["title"] for t in backlog] == ["Loose"]


@pytest.mark.asyncio
async def test_unplanned_task_has_no_invented_start(client):
    """Absent start stays null — the roadmap must be able to tell a real plan
    from a bar it had to infer from the creation date."""
    headers, product_id, area_id = await _bootstrap(client)
    task = (await _make_task(client, headers, product_id, area_id)).json()
    assert task["start_date"] is None
    assert task["estimate_hours"] is None
    assert task["sprint_id"] is None


@pytest.mark.asyncio
async def test_drag_past_own_end_rejected(client):
    """The Gantt writes start/due on drag; a resulting negative window is
    refused before it is stored."""
    headers, product_id, area_id = await _bootstrap(client)
    task = (
        await _make_task(
            client,
            headers,
            product_id,
            area_id,
            start_date="2026-09-02",
            due_date="2026-09-05",
        )
    ).json()

    resp = await client.patch(
        f"/tasks/{task['id']}", headers=headers, json={"start_date": "2026-09-09"}
    )
    assert resp.status_code == 422, resp.text

    ok = await client.patch(
        f"/tasks/{task['id']}",
        headers=headers,
        json={"start_date": "2026-09-09", "due_date": "2026-09-12"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["start_date"] == "2026-09-09"


@pytest.mark.asyncio
async def test_planning_changes_are_journaled(client):
    headers, product_id, area_id = await _bootstrap(client)
    sprint = (await _make_sprint(client, headers, product_id)).json()
    task = (await _make_task(client, headers, product_id, area_id)).json()

    await client.patch(
        f"/tasks/{task['id']}",
        headers=headers,
        json={"sprint_id": sprint["id"], "start_date": "2026-09-03", "estimate_hours": "4.00"},
    )
    events = (await client.get(f"/tasks/{task['id']}/events", headers=headers)).json()
    changed = {e["field"] for e in events if e["kind"] == "field_changed"}
    assert {"sprint_id", "start_date", "estimate_hours"} <= changed


# ---------------------------------------------------------------------------
# Stats, closing, burndown
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stats_count_unestimated_separately(client):
    headers, product_id, area_id = await _bootstrap(client)
    sprint = (await _make_sprint(client, headers, product_id)).json()

    await _make_task(
        client, headers, product_id, area_id, title="A", sprint_id=sprint["id"],
        estimate_hours="5.00",
    )
    await _make_task(client, headers, product_id, area_id, title="B", sprint_id=sprint["id"])

    stats = (await client.get(f"/sprints/{sprint['id']}", headers=headers)).json()["stats"]
    assert stats["tasks"] == 2
    assert stats["estimated_hours"] == "5.00"
    assert stats["unestimated"] == 1


@pytest.mark.asyncio
async def test_close_moves_unfinished_and_keeps_done(client):
    headers, product_id, area_id = await _bootstrap(client)
    current = (await _make_sprint(client, headers, product_id, name="S-1")).json()
    following = (
        await _make_sprint(
            client,
            headers,
            product_id,
            name="S-2",
            starts_on="2026-09-15",
            ends_on="2026-09-28",
        )
    ).json()

    done = (
        await _make_task(
            client, headers, product_id, area_id, title="Done", sprint_id=current["id"]
        )
    ).json()
    await client.patch(f"/tasks/{done['id']}", headers=headers, json={"status": "done"})
    leftover = (
        await _make_task(
            client, headers, product_id, area_id, title="Leftover", sprint_id=current["id"]
        )
    ).json()

    direct_close = await client.patch(
        f"/sprints/{current['id']}", headers=headers, json={"state": "closed"},
    )
    assert direct_close.status_code == 422, direct_close.text

    resp = await client.post(
        f"/sprints/{current['id']}/close",
        headers=headers,
        json={"move_to_sprint_id": following["id"]},
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["moved_tasks"] == 1
    assert result["sprint"]["state"] == "closed"
    assert result["sprint"]["closed_at"] is not None

    moved = (await client.get(f"/tasks/{leftover['id']}", headers=headers)).json()
    assert moved["sprint_id"] == following["id"]
    # Finished work stays with the sprint that did it.
    kept = (await client.get(f"/tasks/{done['id']}", headers=headers)).json()
    assert kept["sprint_id"] == current["id"]


@pytest.mark.asyncio
async def test_close_without_target_returns_tasks_to_backlog(client):
    headers, product_id, area_id = await _bootstrap(client)
    sprint = (await _make_sprint(client, headers, product_id)).json()
    task = (
        await _make_task(client, headers, product_id, area_id, sprint_id=sprint["id"])
    ).json()

    resp = await client.post(f"/sprints/{sprint['id']}/close", headers=headers, json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["moved_to_sprint_id"] is None
    assert (await client.get(f"/tasks/{task['id']}", headers=headers)).json()["sprint_id"] is None


@pytest.mark.asyncio
async def test_close_into_closed_sprint_rejected(client):
    headers, product_id, _ = await _bootstrap(client)
    a = (await _make_sprint(client, headers, product_id, name="S-1")).json()
    b = (
        await _make_sprint(
            client, headers, product_id, name="S-2", starts_on="2026-09-15",
            ends_on="2026-09-28",
        )
    ).json()
    await client.post(f"/sprints/{b['id']}/close", headers=headers, json={})

    resp = await client.post(
        f"/sprints/{a['id']}/close", headers=headers, json={"move_to_sprint_id": b["id"]}
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_deleting_sprint_returns_tasks_to_backlog(client):
    headers, product_id, area_id = await _bootstrap(client)
    sprint = (await _make_sprint(client, headers, product_id)).json()
    task = (
        await _make_task(client, headers, product_id, area_id, sprint_id=sprint["id"])
    ).json()

    assert (await client.delete(f"/sprints/{sprint['id']}", headers=headers)).status_code == 204
    kept = await client.get(f"/tasks/{task['id']}", headers=headers)
    assert kept.status_code == 200, kept.text
    assert kept.json()["sprint_id"] is None


@pytest.mark.asyncio
async def test_burndown_excludes_unestimated_and_stops_at_today(client):
    """A sprint running right now: completed hours leave the curve, unestimated
    tasks are reported but never counted, and no point is drawn past today."""
    headers, product_id, area_id = await _bootstrap(client)
    today = datetime.now(UTC).date()
    starts = today - timedelta(days=2)
    ends = today + timedelta(days=5)
    sprint = (
        await _make_sprint(
            client,
            headers,
            product_id,
            name="Live",
            starts_on=starts.isoformat(),
            ends_on=ends.isoformat(),
            capacity_hours="20.00",
        )
    ).json()

    finished = (
        await _make_task(
            client, headers, product_id, area_id, title="Done",
            sprint_id=sprint["id"], estimate_hours="4.00",
        )
    ).json()
    await _make_task(
        client, headers, product_id, area_id, title="Open",
        sprint_id=sprint["id"], estimate_hours="6.00",
    )
    await _make_task(
        client, headers, product_id, area_id, title="No estimate", sprint_id=sprint["id"]
    )
    await client.patch(f"/tasks/{finished['id']}", headers=headers, json={"status": "done"})

    curve = (await client.get(f"/sprints/{sprint['id']}/burndown", headers=headers)).json()
    assert curve["total_hours"] == "10.00"  # 4 + 6; the unestimated task is not 0 h
    assert curve["unestimated"] == 1
    assert curve["capacity_hours"] == "20.00"

    days = [p["day"] for p in curve["points"]]
    assert days[0] == starts.isoformat()
    assert days[-1] == today.isoformat()  # the future is not drawn
    assert curve["truncated_at"] == today.isoformat()

    # The completed task burnt down today; 6 h stay open.
    assert float(curve["points"][-1]["remaining_hours"]) == 6.0
    assert float(curve["points"][0]["remaining_hours"]) == 10.0


@pytest.mark.asyncio
async def test_burndown_ignores_reopened_completion(client):
    """Completed-then-reopened work is open again, so its hours come back."""
    headers, product_id, area_id = await _bootstrap(client)
    today = date.today()
    sprint = (
        await _make_sprint(
            client,
            headers,
            product_id,
            starts_on=(today - timedelta(days=1)).isoformat(),
            ends_on=(today + timedelta(days=3)).isoformat(),
        )
    ).json()
    task = (
        await _make_task(
            client, headers, product_id, area_id, sprint_id=sprint["id"], estimate_hours="3.00"
        )
    ).json()

    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"status": "done"})
    await client.patch(f"/tasks/{task['id']}", headers=headers, json={"status": "in_progress"})

    curve = (await client.get(f"/sprints/{sprint['id']}/burndown", headers=headers)).json()
    assert float(curve["points"][-1]["remaining_hours"]) == 3.0
