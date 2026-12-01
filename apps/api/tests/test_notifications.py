"""Notification dispatch on agent events.

Asserts the contract's rules via a capturing console adapter:
  * question / blocker -> the reporter is alerted (``silent=False``)
  * done -> the reporter is notified silently (``silent=True``)
  * the reporter's *telegram* channel address is resolved and used
  * no registered channel (or no reporter) -> nothing sent, request unaffected
  * thought / action / progress -> never notify
"""

from __future__ import annotations

import uuid

import pytest

from app.models import AgentSession, Member, MemberChannel, Product, Task, Workspace
from app.services import agent_dispatch
from app.services import tasks as tasks_svc
from app.services.notifications import ConsoleAdapter, TelegramAdapter, dispatch_to_member


async def _arrange(db_session, *, with_channel=True):
    """Create a workspace, a human reporter (optionally with a telegram
    channel), an agent assignee, a product+task assigned to the agent, and an
    active session. Returns (task, agent, reporter)."""
    ws = Workspace(name="WS", slug=f"ws-{uuid.uuid4().hex[:8]}")
    db_session.add(ws)
    await db_session.flush()

    reporter = Member(
        workspace_id=ws.id, kind="human", display_name="Reporter", email="r@x.example"
    )
    agent = Member(workspace_id=ws.id, kind="agent", display_name="Builder")
    product = Product(workspace_id=ws.id, name="P", area_levels=[])
    db_session.add_all([reporter, agent, product])
    await db_session.flush()

    if with_channel:
        db_session.add(
            MemberChannel(member_id=reporter.id, channel="telegram", address="555000")
        )

    task = Task(
        workspace_id=ws.id,
        product_id=product.id,
        type_key="feature",
        title="Add export",
        status="in_progress",
        priority="medium",
        assignee_id=agent.id,
        reporter_id=reporter.id,
        custom_fields={},
    )
    db_session.add(task)
    await db_session.flush()

    db_session.add(AgentSession(task_id=task.id, agent_id=agent.id, state="active"))
    await db_session.flush()
    return task, agent, reporter


@pytest.mark.asyncio
async def test_question_alerts_reporter_not_silent(db_session):
    task, agent, reporter = await _arrange(db_session)
    adapter = ConsoleAdapter()

    await agent_dispatch.record_event(
        db_session,
        task=task,
        agent=agent,
        event_type="question",
        body="Which one?",
        channel=adapter,
    )

    assert len(adapter.sent) == 1
    sent = adapter.sent[0]
    assert sent["member_id"] == reporter.id
    assert sent["event"] == "question"
    assert sent["silent"] is False  # alert
    assert "question" in sent["text"].lower()


@pytest.mark.asyncio
async def test_blocker_alerts_reporter_not_silent(db_session):
    task, agent, reporter = await _arrange(db_session)
    adapter = ConsoleAdapter()

    await agent_dispatch.record_event(
        db_session, task=task, agent=agent, event_type="blocker", body="stuck", channel=adapter
    )

    assert adapter.sent[0]["silent"] is False
    assert adapter.sent[0]["event"] == "blocker"


@pytest.mark.asyncio
async def test_done_notifies_reporter_silently(db_session):
    task, agent, reporter = await _arrange(db_session)
    adapter = ConsoleAdapter()

    await agent_dispatch.record_event(
        db_session, task=task, agent=agent, event_type="done", body=None, channel=adapter
    )

    assert len(adapter.sent) == 1
    assert adapter.sent[0]["event"] == "done"
    assert adapter.sent[0]["silent"] is True  # FYI, no buzz


@pytest.mark.asyncio
async def test_progress_does_not_notify(db_session):
    task, agent, reporter = await _arrange(db_session)
    adapter = ConsoleAdapter()

    await agent_dispatch.record_event(
        db_session, task=task, agent=agent, event_type="progress", body="50%", channel=adapter
    )
    assert adapter.sent == []


@pytest.mark.asyncio
async def test_no_channel_means_no_send_but_event_still_recorded(db_session):
    task, agent, reporter = await _arrange(db_session, with_channel=False)
    adapter = ConsoleAdapter()

    activity, state = await agent_dispatch.record_event(
        db_session, task=task, agent=agent, event_type="question", body="hi", channel=adapter
    )
    # Nothing delivered (no channel), but the event + state transition stand.
    assert adapter.sent == []
    assert state == "awaiting_input"
    assert activity.type == "elicitation"


@pytest.mark.asyncio
async def test_dispatch_resolves_telegram_address(db_session):
    """The dispatcher hands the reporter's telegram chat_id to a Telegram
    adapter (without actually hitting the network — we stub ``send``)."""
    _task, _agent, reporter = await _arrange(db_session)

    captured: dict = {}

    class _SpyTelegram(TelegramAdapter):
        async def send(self, *, member, event, text, silent, address):  # noqa: ANN001
            captured["chat_id"] = address  # resolved + passed per-call
            captured["silent"] = silent
            return True

    adapter = _SpyTelegram(token="x")
    ok = await dispatch_to_member(
        db_session, member=reporter, event="blocker", text="t", silent=False, channel=adapter
    )
    assert ok is True
    assert captured["chat_id"] == "555000"  # resolved from the member_channel row
    assert captured["silent"] is False


@pytest.mark.asyncio
async def test_dispatch_to_none_member_is_noop(db_session):
    adapter = ConsoleAdapter()
    ok = await dispatch_to_member(
        db_session, member=None, event="done", text="t", silent=True, channel=adapter
    )
    assert ok is False
    assert adapter.sent == []


@pytest.mark.asyncio
async def test_adapter_send_never_raises_on_network_error(db_session):
    """TelegramAdapter swallows transport errors and returns False."""
    _task, _agent, reporter = await _arrange(db_session)
    # Token/host are bogus; httpx will error out. Must not raise.
    adapter = TelegramAdapter(token="bogus")
    member = reporter
    result = await adapter.send(
        member=member, event="done", text="t", silent=True, address="555000"
    )
    assert result is False


# ---------------------------------------------------------------------------
# Human-driven status-change notifications (board drag / Gantt / PATCH).
# ---------------------------------------------------------------------------


async def _arrange_human_task(db_session, *, status="todo", with_channel=True, with_reporter=True):
    """A task owned by ``reporter`` (optionally with a telegram channel) and a
    distinct human ``actor`` who performs the status change. Returns
    (task, actor, reporter)."""
    ws = Workspace(name="WS", slug=f"ws-{uuid.uuid4().hex[:8]}")
    db_session.add(ws)
    await db_session.flush()

    reporter = Member(workspace_id=ws.id, kind="human", display_name="Owner", email="o@x.example")
    actor = Member(workspace_id=ws.id, kind="human", display_name="Mover", email="m@x.example")
    product = Product(workspace_id=ws.id, name="P", area_levels=[])
    db_session.add_all([reporter, actor, product])
    await db_session.flush()

    if with_channel:
        db_session.add(MemberChannel(member_id=reporter.id, channel="telegram", address="777111"))

    task = Task(
        workspace_id=ws.id,
        product_id=product.id,
        type_key="feature",
        title="Ship Gantt",
        status=status,
        priority="medium",
        reporter_id=reporter.id if with_reporter else None,
        custom_fields={},
    )
    db_session.add(task)
    await db_session.flush()
    return task, actor, reporter


@pytest.mark.asyncio
async def test_status_to_in_progress_notifies_reporter(db_session):
    task, actor, reporter = await _arrange_human_task(db_session, status="todo")
    adapter = ConsoleAdapter()

    ok = await tasks_svc.notify_status_transition(
        db_session,
        task=task,
        actor=actor,
        old_status="todo",
        new_status="in_progress",
        channel=adapter,
    )

    assert ok is True
    assert len(adapter.sent) == 1
    sent = adapter.sent[0]
    assert sent["member_id"] == reporter.id  # the owner, not the actor
    assert sent["event"] == "status_started"
    assert sent["silent"] is False
    assert "In progress" in sent["text"]
    assert "Ship Gantt" in sent["text"]
    assert "Mover" in sent["text"]  # who moved it


@pytest.mark.asyncio
async def test_status_to_done_notifies_reporter(db_session):
    task, actor, _reporter = await _arrange_human_task(db_session, status="in_progress")
    adapter = ConsoleAdapter()

    await tasks_svc.notify_status_transition(
        db_session,
        task=task,
        actor=actor,
        old_status="in_progress",
        new_status="done",
        channel=adapter,
    )

    assert len(adapter.sent) == 1
    assert adapter.sent[0]["event"] == "status_completed"
    assert "Done" in adapter.sent[0]["text"]  # the workspace's status label


@pytest.mark.asyncio
async def test_move_within_started_category_does_not_renotify(db_session):
    """in_progress -> review are both the "started" category — no second ping."""
    task, actor, _reporter = await _arrange_human_task(db_session, status="in_progress")
    adapter = ConsoleAdapter()

    ok = await tasks_svc.notify_status_transition(
        db_session,
        task=task,
        actor=actor,
        old_status="in_progress",
        new_status="review",
        channel=adapter,
    )

    assert ok is False
    assert adapter.sent == []


@pytest.mark.asyncio
async def test_unwatched_category_does_not_notify(db_session):
    """backlog -> todo (backlog -> unstarted) is not a watched transition."""
    task, actor, _reporter = await _arrange_human_task(db_session, status="backlog")
    adapter = ConsoleAdapter()

    await tasks_svc.notify_status_transition(
        db_session,
        task=task,
        actor=actor,
        old_status="backlog",
        new_status="todo",
        channel=adapter,
    )
    assert adapter.sent == []


@pytest.mark.asyncio
async def test_status_change_with_no_channel_is_noop(db_session):
    task, actor, _reporter = await _arrange_human_task(
        db_session, status="todo", with_channel=False
    )
    adapter = ConsoleAdapter()

    ok = await tasks_svc.notify_status_transition(
        db_session,
        task=task,
        actor=actor,
        old_status="todo",
        new_status="in_progress",
        channel=adapter,
    )
    assert ok is False
    assert adapter.sent == []


# ---------------------------------------------------------------------------
# Comment @-mention notifications.
# ---------------------------------------------------------------------------


async def _arrange_mention(db_session, *, with_channel=True):
    """A task, its comment ``author``, and a second member who gets @-tagged
    (optionally with a telegram channel). Returns (task, author, mentioned)."""
    ws = Workspace(name="WS", slug=f"ws-{uuid.uuid4().hex[:8]}")
    db_session.add(ws)
    await db_session.flush()

    author = Member(workspace_id=ws.id, kind="human", display_name="Кир", email="k@x.example")
    mentioned = Member(workspace_id=ws.id, kind="human", display_name="Майя", email="m@x.example")
    product = Product(workspace_id=ws.id, name="P", area_levels=[])
    db_session.add_all([author, mentioned, product])
    await db_session.flush()

    if with_channel:
        db_session.add(MemberChannel(member_id=mentioned.id, channel="telegram", address="42"))

    task = Task(
        workspace_id=ws.id,
        product_id=product.id,
        type_key="feature",
        title="Комментарии",
        status="in_progress",
        priority="medium",
        reporter_id=author.id,
        custom_fields={},
    )
    db_session.add(task)
    await db_session.flush()
    return task, author, mentioned


@pytest.mark.asyncio
async def test_comment_mention_notifies_tagged_member(db_session):
    from app.services.comments import notify_mentions

    task, author, mentioned = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    delivered = await notify_mentions(
        db_session,
        task=task,
        author=author,
        mentioned_member_ids=[mentioned.id],
        body="@Майя глянь пожалуйста",
        channel=adapter,
    )

    assert delivered == 1
    assert len(adapter.sent) == 1
    sent = adapter.sent[0]
    assert sent["member_id"] == mentioned.id
    assert sent["event"] == "mentioned"
    assert sent["silent"] is False  # a mention is an alert, not a silent FYI
    assert "Кир" in sent["text"]  # who tagged them
    assert "Комментарии" in sent["text"]  # the task title
    assert "глянь" in sent["text"]  # a snippet of the comment body


@pytest.mark.asyncio
async def test_comment_self_mention_is_skipped(db_session):
    from app.services.comments import notify_mentions

    task, author, _mentioned = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    delivered = await notify_mentions(
        db_session,
        task=task,
        author=author,
        mentioned_member_ids=[author.id],  # tagging yourself → no ping
        body="note to self",
        channel=adapter,
    )
    assert delivered == 0
    assert adapter.sent == []


@pytest.mark.asyncio
async def test_comment_mention_foreign_member_ignored(db_session):
    from app.services.comments import notify_mentions

    task, author, _mentioned = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    delivered = await notify_mentions(
        db_session,
        task=task,
        author=author,
        mentioned_member_ids=[uuid.uuid4()],  # not a member of this workspace
        body="hi @ghost",
        channel=adapter,
    )
    assert delivered == 0
    assert adapter.sent == []


# ---------------------------------------------------------------------------
# Assignment notifications.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_assignment_notifies_new_assignee(db_session):
    # Reuse the mention arrange: `mentioned` has a telegram channel; treat
    # `author` as the actor doing the assigning and `mentioned` as the assignee.
    task, actor, assignee = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    ok = await tasks_svc.notify_assignment(
        db_session, task=task, actor=actor, new_assignee_id=assignee.id, channel=adapter
    )

    assert ok is True
    assert len(adapter.sent) == 1
    sent = adapter.sent[0]
    assert sent["member_id"] == assignee.id
    assert sent["event"] == "assigned"
    assert sent["silent"] is False
    assert "Комментарии" in sent["text"]  # the task title
    assert "Кир" in sent["text"]  # who assigned it (the actor)


@pytest.mark.asyncio
async def test_self_assignment_does_not_ping(db_session):
    task, actor, _assignee = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    ok = await tasks_svc.notify_assignment(
        db_session, task=task, actor=actor, new_assignee_id=actor.id, channel=adapter
    )
    assert ok is False
    assert adapter.sent == []


@pytest.mark.asyncio
async def test_assignment_cleared_does_not_ping(db_session):
    task, actor, _assignee = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    ok = await tasks_svc.notify_assignment(
        db_session, task=task, actor=actor, new_assignee_id=None, channel=adapter
    )
    assert ok is False
    assert adapter.sent == []


# ---------------------------------------------------------------------------
# Description @-mention notifications (notify only newly-added tags).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_description_mention_notifies_newly_tagged(db_session):
    task, actor, mentioned = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    n = await tasks_svc.notify_description_mentions(
        db_session,
        task=task,
        actor=actor,
        mentioned_member_ids=[mentioned.id],
        new_description="cc @Майя посмотри пожалуйста",
        old_description="",
        channel=adapter,
    )

    assert n == 1
    assert adapter.sent[0]["member_id"] == mentioned.id
    assert adapter.sent[0]["event"] == "mentioned"
    assert "описании" in adapter.sent[0]["text"]


@pytest.mark.asyncio
async def test_description_mention_not_renotified_when_unchanged(db_session):
    """A mention already present in the old description isn't re-pinged on save."""
    task, actor, mentioned = await _arrange_mention(db_session)
    adapter = ConsoleAdapter()

    n = await tasks_svc.notify_description_mentions(
        db_session,
        task=task,
        actor=actor,
        mentioned_member_ids=[mentioned.id],
        new_description="cc @Майя — правка текста",
        old_description="cc @Майя — исходный текст",
        channel=adapter,
    )
    assert n == 0
    assert adapter.sent == []
