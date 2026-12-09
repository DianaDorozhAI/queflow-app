"""QueviFlow API entrypoint."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text

from app import __version__
from app.api import (
    agent_tasks,
    agents,
    ai,
    auth,
    channels,
    companies,
    contacts,
    deals,
    github,
    github_signin,
    github_webhooks,
    journal,
    members,
    products,
    context_documents, project_rules,
    sprints,
    tasks,
    tokens,
)
from app.config import settings
from app.database import SessionLocal, engine
from app.mcp_server import mcp
from app.models import Workspace
from app.services.ai_workflows import run_worker
from app.services import github_rule_deliveries
from app.services.config_loader import (
    ConfigError,
    load_config_file,
    load_config_into_workspace,
    workspace_matches_config,
)

logger = logging.getLogger("queflow")


async def _reseed_stale_workspaces() -> None:
    """On startup, align every workspace's product structure with the deployment
    config — so a config change (EN→RU, new task types/areas) applies on the next
    deploy WITHOUT waiting for a login/embed. Idempotent (matching workspaces are
    skipped); never raises (must not block boot)."""
    try:
        config = load_config_file(settings.product_config)
    except ConfigError:
        return
    try:
        async with SessionLocal() as session:
            workspaces = (await session.execute(select(Workspace))).scalars().all()
            changed = 0
            for ws in workspaces:
                if not await workspace_matches_config(session, ws.id, config):
                    await load_config_into_workspace(session, ws.id, config)
                    changed += 1
            if changed:
                await session.commit()
            logger.info("startup reseed: %d workspace(s) updated", changed)
    except Exception:  # noqa: BLE001 — must never block container boot
        logger.exception("startup reseed failed (non-fatal)")


def create_app() -> FastAPI:
    """Build the QueviFlow ASGI app: REST routers + the MCP server, one process.

    A factory (rather than module-level wiring) because the MCP Streamable-HTTP
    sub-app owns a session manager whose ``.run()`` may fire only once per
    instance — so each app needs its own freshly built ``mcp.http_app()`` and
    lifespan. Production uses the ``app`` singleton below; tests build throwaway
    instances. ``uvicorn app.main:app`` is unaffected.
    """
    # Phase 3 — MCP server. Streamable-HTTP ASGI sub-app, mounted at /mcp so MCP
    # clients (Claude Code / Agent SDK) and the REST API + /docs share one
    # process. Its lifespan must run so the session manager starts; a nested/
    # un-run lifespan would leave the transport uninitialised
    # (modelcontextprotocol/python-sdk#1367), so we adopt it below.
    mcp_app = mcp.http_app(path="/", transport="streamable-http")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Run the MCP app's own lifespan (starts its session manager) alongside
        # ours. Startup / shutdown hooks (e.g. ARQ pool) go here as features land.
        async with mcp_app.lifespan(app):
            # Bring existing workspaces in line with the current product config
            # (e.g. EN→RU, new task types) on every boot — no login required.
            # Production only: dev/tests seed their own fixtures and must not have
            # boot mutate their DB.
            if settings.env == "production":
                # Fail fast rather than silently signing JWTs with the public
                # default key — that would let anyone forge a token for any
                # workspace (full auth bypass). A misconfigured deploy should
                # refuse to boot, not run insecurely.
                if settings.secret_key == "change-me":
                    raise RuntimeError(
                        "QUEFLOW_SECRET_KEY must be set in production; refusing to "
                        "boot with the default signing key."
                    )
                await _reseed_stale_workspaces()
            workers = []
            if settings.model_encryption_key:
                factory = getattr(app.state, "ai_session_factory", SessionLocal)
                workers.append(asyncio.create_task(run_worker(factory)))
            if github_rule_deliveries.enabled():
                workers.append(asyncio.create_task(github_rule_deliveries.run_worker(SessionLocal)))
            try:
                yield
            finally:
                for worker in workers:
                    worker.cancel()
                await asyncio.gather(*workers, return_exceptions=True)
        await engine.dispose()

    app = FastAPI(
        title="QueviFlow API",
        version=__version__,
        summary="Agent-native task & CRM platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["health"])
    async def health() -> dict:
        return {"status": "ok", "version": __version__, "env": settings.env}

    @app.get("/health/db", tags=["health"])
    async def health_db() -> dict:
        """Readiness probe: confirm the database is reachable (200 or 500)."""
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "reachable"}

    # Feature routers (Increment 2).
    app.include_router(auth.router)
    app.include_router(members.router)
    app.include_router(products.router)
    app.include_router(project_rules.router)
    app.include_router(context_documents.router)
    app.include_router(github.router)
    app.include_router(github_signin.router)
    app.include_router(github_webhooks.router)
    app.include_router(tasks.router)
    app.include_router(sprints.router)
    app.include_router(journal.router)

    # Phase 2A — agent dispatch.
    app.include_router(agents.router)
    app.include_router(ai.router)
    app.include_router(agent_tasks.router)
    app.include_router(channels.router)
    app.include_router(tokens.router)

    # Phase 4 — CRM-light.
    app.include_router(companies.router)
    app.include_router(contacts.router)
    app.include_router(deals.router)

    # Phase 3 — mount the MCP server. Its Streamable-HTTP endpoint is then
    # reachable at POST /mcp/ (path="/" inside the sub-app + this mount prefix).
    # Mounted as an ASGI sub-app (not a router) because FastMCP exposes a
    # Starlette app; its lifespan is wired into ``lifespan`` above.
    app.mount("/mcp", mcp_app)
    return app


app = create_app()
