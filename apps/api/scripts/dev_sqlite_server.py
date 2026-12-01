"""DEV-ONLY launcher: run the Queflow API on a local SQLite file — zero infra.

No Docker, no Postgres, no Redis. Reuses the exact SQLite-compat shims the test
suite relies on (JSONB->JSON, postgresql.UUID->CHAR(36), a gen_random_uuid() UDF)
and overrides the app's DB session dependency to point at a local SQLite file.

This is a convenience for a quick local look / for contributors who can't run
Docker. PRODUCTION uses Postgres via `docker compose up` (see README). The
`attachment`/`comment` tables use portable `CASE WHEN` CHECKs, so they create on
SQLite too — attachments + agent vision work in this dev mode. Blobs land under
`apps/api/<storage_local_path>` (default `./storage`, gitignored).

    cd apps/api && .venv/Scripts/python scripts/dev_sqlite_server.py
    # API on http://localhost:8000  (OpenAPI at /docs)
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

# Make `app` importable regardless of how this script is launched.
APP_DIR = Path(__file__).resolve().parents[1]  # apps/api
REPO_ROOT = Path(__file__).resolve().parents[3]  # repo root
sys.path.insert(0, str(APP_DIR))

# Configure the app via env BEFORE importing it.
_EXAMPLE_CONFIG = REPO_ROOT / "config" / "examples" / "example.yaml"
os.environ.setdefault("QUEFLOW_PRODUCT_CONFIG", str(_EXAMPLE_CONFIG))
os.environ.setdefault("QUEFLOW_SECRET_KEY", "dev-secret-not-for-production")
os.environ.setdefault("QUEFLOW_CORS_ORIGINS_RAW", "http://localhost:5173,http://127.0.0.1:5173")

from sqlalchemy import event  # noqa: E402
from sqlalchemy.dialects.postgresql import JSONB  # noqa: E402
from sqlalchemy.dialects.postgresql import UUID as PG_UUID  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.ext.compiler import compiles  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402


# --- Teach the Postgres-only column types to compile on SQLite ---------------
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN201
    return "JSON"


@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN201
    return "CHAR(36)"


_DB_FILE = "./queflow_dev.sqlite3"  # relative to apps/api (gitignored: *.sqlite3)
engine = create_async_engine(f"sqlite+aiosqlite:///{_DB_FILE}", poolclass=NullPool)


@event.listens_for(engine.sync_engine, "connect")
def _register_gen_random_uuid(dbapi_conn, _record):  # noqa: ANN001
    # Models use server_default=text("gen_random_uuid()"); emit hyphenless hex to
    # match the postgresql.UUID bind processor on the SQLite dialect.
    dbapi_conn.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)


_TABLES = (
    "workspace", "member", "product", "product_area", "task_type",
    "company", "contact", "deal", "sprint", "task",
    "comment", "attachment",
    "api_key", "personal_access_token", "agent_session", "agent_activity", "member_channel",
    "task_event", "model_connection", "managed_agent", "ai_attempt", "ai_launch_template",
)

session_factory = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


async def _override_get_session():
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def _upgrade_dev_task_columns(sync_conn) -> None:
    """Bring older SQLite task tables forward while preserving their rows."""
    from sqlalchemy import text

    cols = {row[1] for row in sync_conn.execute(text("PRAGMA table_info(task)")).fetchall()}
    for column, column_type in (
        ("deal_id", "CHAR(36)"), ("parent_id", "CHAR(36)"), ("company_id", "CHAR(36)"),
        ("sprint_id", "CHAR(36)"), ("start_date", "DATE"), ("estimate_hours", "NUMERIC"),
    ):
        if column not in cols:
            sync_conn.execute(text(f"ALTER TABLE task ADD COLUMN {column} {column_type}"))


async def _init_db() -> None:
    from sqlalchemy import text

    from app.models import Base

    tables = [Base.metadata.tables[name] for name in _TABLES]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
        await conn.run_sync(_upgrade_dev_task_columns)
        for table, field, definition in (
            ("workspace", "crm_stages", "JSON"),
            ("sprint", "company_id", "CHAR(36) REFERENCES company(id) ON DELETE SET NULL"),
        ):
            columns = await conn.execute(text(f"PRAGMA table_info({table})"))
            if field not in {row[1] for row in columns}:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {field} {definition}"))
        await conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_sprint_company_id ON sprint (company_id)")
        )


def main() -> None:
    import asyncio

    import uvicorn

    asyncio.run(_init_db())

    from app.database import get_session
    from app.main import app
    from app.mcp_server import set_session_factory

    app.dependency_overrides[get_session] = _override_get_session
    app.state.ai_session_factory = session_factory
    # The REST routes hit SQLite via the dependency override above; the MCP tools
    # don't go through FastAPI deps, so point their injectable session factory at
    # the SAME SQLite engine. Without this the MCP tools would fall back to
    # SessionLocal (Postgres) and fail in this no-Postgres dev mode.
    set_session_factory(session_factory)
    print(f"Queflow DEV API (SQLite: apps/api/{_DB_FILE.lstrip('./')}) on http://localhost:8000")
    print("  REST + OpenAPI at /docs   |   MCP (Streamable HTTP) at /mcp/")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
