"""Pytest fixtures: an in-memory SQLite database + an ASGI test client.

The production models use PostgreSQL-only column types (``JSONB`` and the
``postgresql.UUID``). We don't touch the models (a migration concern owned by
the Lead); instead we teach those types to compile on SQLite for tests via
``@compiles`` hooks. The ``attachment``/``comment`` tables now use portable
``CASE WHEN`` CHECKs (not Postgres ``::int`` casts), so they create cleanly on
SQLite too and are included below.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from base64 import urlsafe_b64encode
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.fixture
def issue_github_license(monkeypatch):
    from app.config import settings
    from app.services.github_license import Claims

    signing_key = Ed25519PrivateKey.generate()
    monkeypatch.setattr(settings, "github_license_public_key", urlsafe_b64encode(
        signing_key.public_key().public_bytes_raw()
    ).decode())

    def issue(workspace_id, email, expires_at=None):
        payload = Claims(
            plan="queflow-github", workspace_id=workspace_id, email=email,
            expires_at=expires_at or datetime.now(UTC) + timedelta(days=30),
        ).model_dump_json().encode()
        return ".".join(urlsafe_b64encode(value).decode().rstrip("=") for value in (
            payload, signing_key.sign(payload),
        ))

    return issue


@pytest.fixture
def activate_github(client, issue_github_license):
    async def activate(headers, email="owner@acme.example"):
        status = (await client.get("/github/connection", headers=headers)).raise_for_status().json()
        code = issue_github_license(status["team_id"], email)
        result = await client.post("/github/license", headers=headers, json={"email": email, "code": code})
        assert result.raise_for_status().json()["licensed"] is True

    return activate
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.pool import StaticPool


# --- Make Postgres-only types compile on SQLite (tests only) ----------------
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN201
    return "JSON"


@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN201
    return "CHAR(36)"


# Point the app at the example product config and a stable secret. We set env
# vars (covers a fresh settings construction) AND mutate the live settings
# object below (covers the case where settings was already constructed at
# import time) — ``settings`` is a shared singleton, so in-place mutation
# propagates to every ``from app.config import settings`` reference.
# conftest.py is apps/api/tests/conftest.py -> parents[3] == repo root.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_EXAMPLE_CONFIG = _REPO_ROOT / "config" / "examples" / "example.yaml"
os.environ["QUEFLOW_PRODUCT_CONFIG"] = str(_EXAMPLE_CONFIG)
os.environ["QUEFLOW_SECRET_KEY"] = "test-secret-key"


@pytest.fixture(autouse=True)
def _configure_settings():
    """Force test settings regardless of import ordering, and reset caches."""
    from app.config import settings
    from app.services import config_loader

    settings.product_config = str(_EXAMPLE_CONFIG)
    settings.secret_key = "test-secret-key"
    # Isolate attachment blobs in a throwaway temp dir (never the repo ./storage).
    settings.storage_local_path = tempfile.mkdtemp(prefix="queflow-test-storage-")
    config_loader._validator.cache_clear()
    config_loader._load_default_config_cached.cache_clear()
    yield


# Tables exercised by the tests (subset that compiles cleanly on SQLite). The
# Increment-2 core plus the Phase 2A agent-dispatch tables — both groups use
# only IN-list CHECKs, which SQLite parses (unlike the ``attachment`` table's
# Postgres ``::int`` cast, still excluded).
_TEST_TABLES = (
    "workspace",
    "member",
    "product",
    "product_area",
    "task_type",
    "company",
    "contact",
    "deal",
    "sprint",
    "task",
    "comment",
    "attachment",
    "task_event",
    "api_key",
    "personal_access_token",
    "agent_session",
    "agent_activity",
    "member_channel",
    "model_connection",
    "managed_agent",
    "ai_attempt",
    "ai_launch_template",
    "project_rule",
    "context_document",
    "task_rule_link",
    "github_connection",
    "github_identity",
    "task_github_branch",
    "github_rule_delivery",
)


@pytest_asyncio.fixture
async def engine():
    eng = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # one shared connection -> in-memory DB persists
    )

    # The models use ``server_default=text("gen_random_uuid()")`` for PKs (a
    # Postgres function). Register an equivalent SQLite UDF so inserts that
    # omit the id (the normal app path) still get a server-side UUID.
    #
    # NB: emit hyphenless 32-char hex. The postgresql.UUID(as_uuid=True) *bind*
    # processor renders bound UUIDs as ``uuid.hex`` (no hyphens) on the SQLite
    # dialect, so a server default must use the same format or ``WHERE id = :x``
    # comparisons silently miss.
    @event.listens_for(eng.sync_engine, "connect")
    def _register_gen_random_uuid(dbapi_conn, _record):  # noqa: ANN001
        dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)
        dbapi_conn.create_function("queflow_casefold", 1, str.casefold)

    # Import here so the @compiles hooks above are registered first.
    from app.models import Base

    tables = [Base.metadata.tables[name] for name in _TEST_TABLES]
    async with eng.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    try:
        yield eng
    finally:
        await eng.dispose()


@pytest_asyncio.fixture
async def session_factory(engine):
    return async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@pytest_asyncio.fixture
async def client(session_factory) -> AsyncGenerator:
    import httpx

    from app.database import get_session
    from app.main import app

    async def _override_get_session() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_session] = _override_get_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def db_session(session_factory) -> AsyncGenerator[AsyncSession, None]:
    """A standalone session for arranging/asserting DB state in tests."""
    async with session_factory() as session:
        yield session
        await session.commit()
