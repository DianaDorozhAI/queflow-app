"""End-to-end tests for the Phase 3 MCP server.

We drive the **real** mounted ASGI app over FastMCP's own ``Client`` +
Streamable-HTTP transport, connecting with an ``X-API-Key`` header. Going over
the HTTP path (rather than the in-memory client) is deliberate: the tools
authenticate from the request headers via ``get_http_headers()``, and the
in-memory transport carries no HTTP headers (PrefectHQ/fastmcp#1500) — so only
the HTTP path exercises the auth + per-agent scoping the contract requires.

No socket/uvicorn though: the FastMCP client's ``httpx_client_factory`` is
pointed at the app through ``httpx.ASGITransport``, so everything runs in-process
on the test's event loop. We enter the app's real ``lifespan`` once per test so
the MCP Streamable-HTTP session manager is started.

DB: the same in-memory SQLite recipe as ``conftest.py`` (its ``@compiles`` shims
register globally on import). One engine backs both REST seeding (via the
``get_session`` dependency override) and the MCP tools (via
``mcp_server.set_session_factory``), so they share one database.
"""

from __future__ import annotations

import asyncio
import base64
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

# In-process base URL — only the path matters; ASGITransport ignores the host.
_BASE_URL = "http://mcp-test"
_MCP_URL = f"{_BASE_URL}/mcp/"


class _LifespanRunner:
    """Drive an ASGI app's lifespan inside a single dedicated task.

    The MCP Streamable-HTTP session manager runs an anyio task group / cancel
    scope that must be entered and exited in the *same* task. A yielding
    async-generator fixture can have pytest-asyncio finalize it in a different
    task, which trips anyio's "exit cancel scope in a different task" guard. So
    we run the whole lifespan (startup→shutdown) in one background task and just
    signal it — a minimal, dependency-free ``LifespanManager``.
    """

    def __init__(self, app):
        self._app = app
        self._startup_done = asyncio.Event()
        self._shutdown = asyncio.Event()
        self._shutdown_done = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._error: BaseException | None = None

    async def _run(self) -> None:
        receive_q: asyncio.Queue = asyncio.Queue()
        await receive_q.put({"type": "lifespan.startup"})

        async def receive():
            return await receive_q.get()

        async def send(message):
            if message["type"] == "lifespan.startup.complete":
                self._startup_done.set()
            elif message["type"] == "lifespan.startup.failed":
                self._startup_done.set()
            elif message["type"] == "lifespan.shutdown.complete":
                self._shutdown_done.set()

        async def feed_shutdown():
            await self._shutdown.wait()
            await receive_q.put({"type": "lifespan.shutdown"})

        feeder = asyncio.create_task(feed_shutdown())
        try:
            await self._app(
                {"type": "lifespan", "asgi": {"version": "3.0"}}, receive, send
            )
        except BaseException as exc:  # surface a lifespan failure to the test
            self._error = exc
            self._startup_done.set()
            self._shutdown_done.set()
        finally:
            feeder.cancel()

    async def __aenter__(self) -> _LifespanRunner:
        self._task = asyncio.create_task(self._run())
        await self._startup_done.wait()
        if self._error is not None:
            raise self._error
        return self

    async def __aexit__(self, *exc) -> None:
        self._shutdown.set()
        await self._shutdown_done.wait()
        if self._task is not None:
            await self._task


class _MCPTestHarness:
    """Bundles a running in-process app: a REST client for seeding and a factory
    for building auth-scoped MCP clients."""

    def __init__(self, rest: httpx.AsyncClient, asgi: httpx.ASGITransport):
        self.rest = rest
        self._asgi = asgi

    def _client_factory(self, headers=None, timeout=None, auth=None, **kwargs):
        """An httpx client bound to the app via ASGITransport. FastMCP calls this
        with the transport's ``headers`` (our ``X-API-Key``) so they reach the
        tools' ``get_http_headers()``. Accepts/forwards FastMCP's extra kwargs
        (e.g. ``follow_redirects``)."""
        kwargs.setdefault("follow_redirects", True)
        kwargs["timeout"] = timeout or 30.0
        kwargs["base_url"] = _BASE_URL
        kwargs["transport"] = self._asgi
        if headers:
            kwargs["headers"] = headers
        if auth:
            kwargs["auth"] = auth
        return httpx.AsyncClient(**kwargs)

    def mcp_client(self, *, api_key: str | None = None, bearer: str | None = None) -> Client:
        """A FastMCP client authenticating with the given Queflow key (as
        ``X-API-Key`` or ``Authorization: Bearer``), or none at all."""
        headers: dict[str, str] = {}
        if api_key is not None:
            headers["X-API-Key"] = api_key
        if bearer is not None:
            headers["Authorization"] = f"Bearer {bearer}"
        return Client(
            StreamableHttpTransport(
                url=_MCP_URL, headers=headers, httpx_client_factory=self._client_factory
            )
        )


@pytest_asyncio.fixture
async def mcp(monkeypatch) -> AsyncIterator[_MCPTestHarness]:
    """Boot the mounted FastAPI+MCP app in-process over one shared in-memory
    SQLite DB, with the app's real lifespan running (MCP session manager up)."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # one shared connection so the in-memory DB persists
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _register_gen_random_uuid(dbapi_conn, _record):  # noqa: ANN001
        # Models default PKs with server_default text("gen_random_uuid()"); emit
        # hyphenless hex to match the postgresql.UUID bind processor on SQLite.
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)

    # Reuse the exact table subset the conftest creates (compiles cleanly on SQLite).
    from app.models import Base
    from tests.conftest import _TEST_TABLES

    tables = [Base.metadata.tables[name] for name in _TEST_TABLES]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))

    factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)

    async def _override_get_session():
        async with factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    from app import mcp_server
    from app.database import get_session
    from app.main import create_app

    # A fresh app per test: the MCP Streamable-HTTP session manager's .run() may
    # fire only once per instance, so reusing one app across tests would fail on
    # the second lifespan entry.
    app = create_app()
    app.dependency_overrides[get_session] = _override_get_session
    # MCP tools don't go through FastAPI deps — point their injectable factory at
    # the SAME SQLite engine (monkeypatch auto-restores the module global after).
    monkeypatch.setattr(mcp_server, "_session_factory", factory)

    asgi = httpx.ASGITransport(app=app)
    # Enter the app's real lifespan so the MCP Streamable-HTTP session manager runs.
    async with _LifespanRunner(app):
        async with httpx.AsyncClient(transport=asgi, base_url=_BASE_URL, timeout=10.0) as rest:
            try:
                yield _MCPTestHarness(rest, asgi)
            finally:
                app.dependency_overrides.clear()
    await engine.dispose()


# --- REST seeding helpers (mirror tests/test_agent_tasks.py) ----------------
async def _signup(rest: httpx.AsyncClient, slug="acme", email="owner@acme.example") -> dict:
    body = {
        "workspace_name": f"WS {slug}",
        "slug": slug,
        "email": email,
        "password": "supersecret1",
        "display_name": "Owner",
    }
    resp = await rest.post("/auth/signup", json=body)
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _bootstrap_agent_task(rest: httpx.AsyncClient, headers: dict) -> dict:
    """Create an agent + key + a feature task assigned to that agent.

    Returns ``{agent_id, raw_key, task_id, product_id, area_id}``.
    """
    product_id = (await rest.get("/products", headers=headers)).json()[0]["id"]
    areas = (await rest.get(f"/products/{product_id}/areas", headers=headers)).json()
    area_id = areas[0]["children"][0]["children"][0]["id"]

    agent_id = (
        await rest.post("/agents", headers=headers, json={"display_name": "Builder"})
    ).json()["id"]
    raw_key = (await rest.post(f"/agents/{agent_id}/keys", headers=headers, json={})).json()[
        "raw_key"
    ]
    task_id = (
        await rest.post(
            "/tasks",
            headers=headers,
            json={
                "product_id": product_id,
                "type_key": "feature",
                "title": "Add CSV export",
                "area_id": area_id,
                "assignee_id": agent_id,
                "custom_fields": {"what": "export to CSV"},
            },
        )
    ).json()["id"]
    return {
        "agent_id": agent_id,
        "raw_key": raw_key,
        "task_id": task_id,
        "product_id": product_id,
        "area_id": area_id,
    }


def _rows(result) -> list:
    """A list-returning tool's payload. FastMCP wraps a non-object top-level
    return under ``structured_content['result']`` (``.data`` would be opaque
    ``Root`` models since list-of-dict has no element schema)."""
    return result.structured_content["result"]


# --- the full lifecycle over MCP --------------------------------------------
@pytest.mark.asyncio
async def test_full_lifecycle_over_mcp(mcp):
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        # The task-lifecycle + thread tools are advertised.
        tools = {t.name for t in await client.list_tools()}
        assert tools == {
            "list_my_tasks",
            "get_task",
            "read_attachment",
            "claim_task",
            "post_progress",
            "ask_question",
            "report_blocker",
            "mark_done",
            "read_thread",
            "post_message",
        }

        # list_my_tasks sees the seeded (open) task with the contract's fields.
        listed = _rows(await client.call_tool("list_my_tasks", {}))
        assert [t["id"] for t in listed] == [seed["task_id"]]
        assert listed[0]["title"] == "Add CSV export"
        assert listed[0]["type_key"] == "feature"
        assert listed[0]["status"] == "backlog"
        assert set(listed[0]) == {
            "id",
            "title",
            "type_key",
            "status",
            "priority",
            "area_path",
            "sprint",
            "start_date",
            "due_date",
            "estimate_hours",
        }
        # Planning fields are present but empty on an unplanned task — an agent
        # must be able to tell "no sprint / no start" from "starts today".
        assert listed[0]["sprint"] is None
        assert listed[0]["start_date"] is None
        assert listed[0]["estimate_hours"] is None

        # get_task before claim -> session is null, no activities.
        detail = (await client.call_tool("get_task", {"task_id": seed["task_id"]})).data
        assert detail["session"] is None
        assert detail["activities"] == []
        assert detail["task"]["id"] == seed["task_id"]

        # claim -> active session.
        claimed = (await client.call_tool("claim_task", {"task_id": seed["task_id"]})).data
        assert claimed["session_state"] == "active"

        # post_progress keeps the session active.
        prog = (
            await client.call_tool(
                "post_progress", {"task_id": seed["task_id"], "message": "halfway"}
            )
        ).data
        assert prog == {"ok": True}

        # ask_question -> awaiting_input.
        asked = (
            await client.call_tool(
                "ask_question", {"task_id": seed["task_id"], "question": "Comma or tab?"}
            )
        ).data
        assert asked == {"ok": True}

        # get_task now reflects the session state + activity timeline.
        detail2 = (await client.call_tool("get_task", {"task_id": seed["task_id"]})).data
        assert detail2["session"]["state"] == "awaiting_input"
        assert detail2["task"]["status"] == "in_progress"
        types = [a["type"] for a in detail2["activities"]]
        assert types == ["action", "progress", "elicitation"]  # claimed, progress, question

        # mark_done -> task awaiting_review.
        done = (
            await client.call_tool(
                "mark_done", {"task_id": seed["task_id"], "summary": "Shipped"}
            )
        ).data
        assert done["task_status"] == "awaiting_review"

        # Terminal session: a further event needs a re-claim (409 -> ToolError).
        with pytest.raises(ToolError, match="(?i)claim the task"):
            await client.call_tool(
                "post_progress", {"task_id": seed["task_id"], "message": "oops"}
            )

    # The human sees the same end state over REST.
    task = (await rest.get(f"/tasks/{seed['task_id']}", headers=headers)).json()
    assert task["status"] == "awaiting_review"


@pytest.mark.asyncio
async def test_report_blocker_moves_to_awaiting_input(mcp):
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        await client.call_tool("claim_task", {"task_id": seed["task_id"]})
        blocked = (
            await client.call_tool(
                "report_blocker", {"task_id": seed["task_id"], "message": "Need DB creds"}
            )
        ).data
        assert blocked == {"ok": True}
        detail = (await client.call_tool("get_task", {"task_id": seed["task_id"]})).data
        assert detail["session"]["state"] == "awaiting_input"
        assert [a["type"] for a in detail["activities"]] == ["action", "blocker"]


@pytest.mark.asyncio
async def test_list_my_tasks_status_filter(mcp):
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        # Default open list shows the backlog task; filtering to a closed status hides it.
        assert len(_rows(await client.call_tool("list_my_tasks", {}))) == 1
        assert _rows(await client.call_tool("list_my_tasks", {"status": "awaiting_review"})) == []

        await client.call_tool("claim_task", {"task_id": seed["task_id"]})
        in_prog = _rows(await client.call_tool("list_my_tasks", {"status": "in_progress"}))
        assert [t["id"] for t in in_prog] == [seed["task_id"]]


# --- thread (two-way chat) --------------------------------------------------
@pytest.mark.asyncio
async def test_thread_read_and_post_over_mcp(mcp):
    """A human comment is visible to the agent via ``read_thread``; the agent's
    ``post_message`` reply lands in the same thread the human reads over REST and
    surfaces in ``get_task``'s ``thread`` — the two-way loop, no claim needed."""
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)
    tid = seed["task_id"]

    # Human asks in the thread (REST).
    assert (
        await rest.post(f"/tasks/{tid}/comments", headers=headers, json={"body": "Comma or tab?"})
    ).status_code == 201

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        # Agent reads the human's message.
        thread = _rows(await client.call_tool("read_thread", {"task_id": tid}))
        assert [m["body"] for m in thread] == ["Comma or tab?"]
        assert thread[0]["author_kind"] == "human"

        # Agent replies in the same thread — no claim first.
        posted = (
            await client.call_tool(
                "post_message", {"task_id": tid, "message": "Comma by default."}
            )
        ).data
        assert posted == {"ok": True}

        # get_task surfaces the whole conversation, each side attributed.
        detail = (await client.call_tool("get_task", {"task_id": tid})).data
        by_kind = {m["body"]: m["author_kind"] for m in detail["thread"]}
        assert by_kind == {"Comma or tab?": "human", "Comma by default.": "agent"}

    # The human sees the agent's reply in the same REST thread.
    bodies = {
        c["body"] for c in (await rest.get(f"/tasks/{tid}/comments", headers=headers)).json()
    }
    assert bodies == {"Comma or tab?", "Comma by default."}


# --- auth ------------------------------------------------------------------
@pytest.mark.asyncio
async def test_missing_key_is_rejected(mcp):
    """No API key -> tools cannot resolve an agent; calls error."""
    async with mcp.mcp_client() as client:
        with pytest.raises(ToolError, match="(?i)missing api key"):
            await client.call_tool("list_my_tasks", {})


@pytest.mark.asyncio
async def test_invalid_key_is_rejected(mcp):
    async with mcp.mcp_client(api_key="qf_deadbeef_notarealsecret") as client:
        with pytest.raises(ToolError, match="(?i)invalid or revoked"):
            await client.call_tool("list_my_tasks", {})


@pytest.mark.asyncio
async def test_bearer_authorization_header_is_accepted(mcp):
    """The contract also accepts ``Authorization: Bearer qf_...``."""
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)

    async with mcp.mcp_client(bearer=seed["raw_key"]) as client:
        listed = _rows(await client.call_tool("list_my_tasks", {}))
        assert [t["id"] for t in listed] == [seed["task_id"]]


# --- per-agent scoping (cross-agent / cross-workspace) ----------------------
@pytest.mark.asyncio
async def test_cross_agent_cannot_act_on_anothers_task(mcp):
    """Agent B (same workspace, own key) is not the assignee of A's task -> 403
    semantics surfaced as a ToolError on get_task and claim_task."""
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)  # task assigned to agent A

    other_id = (
        await rest.post("/agents", headers=headers, json={"display_name": "Other"})
    ).json()["id"]
    other_key = (
        await rest.post(f"/agents/{other_id}/keys", headers=headers, json={})
    ).json()["raw_key"]

    async with mcp.mcp_client(api_key=other_key) as client:
        # B doesn't see A's task in its own list.
        assert _rows(await client.call_tool("list_my_tasks", {})) == []
        # B cannot read or claim A's task.
        with pytest.raises(ToolError, match="(?i)not assigned"):
            await client.call_tool("get_task", {"task_id": seed["task_id"]})
        with pytest.raises(ToolError, match="(?i)not assigned"):
            await client.call_tool("claim_task", {"task_id": seed["task_id"]})


@pytest.mark.asyncio
async def test_cross_workspace_task_is_not_found(mcp):
    """An agent in a different workspace must not even learn the task exists
    (404 semantics -> ToolError 'not found')."""
    rest = mcp.rest
    headers_a = await _signup(rest, "acme", "a@acme.example")
    seed_a = await _bootstrap_agent_task(rest, headers_a)

    headers_b = await _signup(rest, "beta", "b@beta.example")
    agent_b = (
        await rest.post("/agents", headers=headers_b, json={"display_name": "B-bot"})
    ).json()["id"]
    key_b = (await rest.post(f"/agents/{agent_b}/keys", headers=headers_b, json={})).json()[
        "raw_key"
    ]

    async with mcp.mcp_client(api_key=key_b) as client:
        with pytest.raises(ToolError, match="(?i)not found"):
            await client.call_tool("get_task", {"task_id": seed_a["task_id"]})


@pytest.mark.asyncio
async def test_event_before_claim_errors(mcp):
    """post_progress without a prior claim -> 409 semantics as a ToolError."""
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        with pytest.raises(ToolError, match="(?i)claim the task"):
            await client.call_tool(
                "post_progress", {"task_id": seed["task_id"], "message": "too early"}
            )


@pytest.mark.asyncio
async def test_invalid_task_id_is_tool_error(mcp):
    """A malformed task_id is a clear ToolError, not an opaque 500."""
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        with pytest.raises(ToolError, match="(?i)not a valid uuid"):
            await client.call_tool("get_task", {"task_id": "not-a-uuid"})


# --- attachments / vision ---------------------------------------------------
_PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@pytest.mark.asyncio
async def test_read_attachment_returns_image_via_vision(mcp):
    """The headline: a human attaches a screenshot to the agent's task, the agent
    discovers it via get_task, and read_attachment returns it as inline image
    content (vision) — the exact bytes, with the right mime."""
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)
    tid = seed["task_id"]

    att = (
        await rest.post(
            f"/tasks/{tid}/attachments",
            headers=headers,
            files={"file": ("bug.png", _PNG_1x1, "image/png")},
        )
    ).json()

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        assert "read_attachment" in {t.name for t in await client.list_tools()}

        detail = (await client.call_tool("get_task", {"task_id": tid})).data
        assert [a["filename"] for a in detail["attachments"]] == ["bug.png"]
        assert detail["attachments"][0]["is_image"] is True
        att_id = detail["attachments"][0]["id"]
        assert att_id == att["id"]

        res = await client.call_tool("read_attachment", {"task_id": tid, "attachment_id": att_id})
        images = [c for c in res.content if getattr(c, "type", None) == "image"]
        assert images, f"expected inline image content, got {res.content!r}"
        assert images[0].mimeType == "image/png"
        assert base64.b64decode(images[0].data) == _PNG_1x1


@pytest.mark.asyncio
async def test_read_attachment_rejects_non_image(mcp):
    """A text attachment isn't vision-viewable -> a clear ToolError (the agent is
    told to use the REST download route instead)."""
    rest = mcp.rest
    headers = await _signup(rest)
    seed = await _bootstrap_agent_task(rest, headers)
    tid = seed["task_id"]
    att = (
        await rest.post(
            f"/tasks/{tid}/attachments",
            headers=headers,
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
    ).json()

    async with mcp.mcp_client(api_key=seed["raw_key"]) as client:
        with pytest.raises(ToolError, match="(?i)not an image"):
            await client.call_tool(
                "read_attachment", {"task_id": tid, "attachment_id": att["id"]}
            )
