"""Async database engine and session management."""

import os
import ssl
import uuid
from collections.abc import AsyncGenerator

from sqlalchemy import URL, event
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings


def _connect_args() -> dict:
    """Driver connect args. For asyncpg/Postgres (incl. Yandex Cloud Managed PG
    behind PgBouncer): disable the server-side statement cache (PgBouncer
    transaction mode rejects prepared statements) and enable TLS when a CA cert
    path is configured. SQLite and other drivers get the defaults."""
    if not settings.database_url.startswith("postgresql+asyncpg"):
        return {}
    args: dict = {"statement_cache_size": 0}
    ca = settings.db_ssl_ca_path
    # Verify against the provider CA when present (the YC root CA is committed
    # at apps/api/certs/ and baked into the image). The os.path.exists guard
    # keeps a missing cert from crashing at import — it degrades to a clear
    # runtime connection error instead, never a silent TLS downgrade.
    if ca and os.path.exists(ca):
        args["ssl"] = ssl.create_default_context(cafile=ca)
    return args


engine = create_async_engine(
    URL.create("sqlite+aiosqlite", database=settings.database_url)
    if settings.env == "desktop"
    else settings.database_url,
    echo=False,
    pool_pre_ping=True,
    connect_args=_connect_args(),
)

if settings.env == "desktop":
    from app import sqlite_types as _sqlite_types  # noqa: F401 — register DDL adapters

    @event.listens_for(engine.sync_engine, "connect")
    def _configure_sqlite(connection, _record):
        connection.isolation_level = None
        connection.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)
        connection.create_function("queflow_casefold", 1, str.casefold)
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()

    @event.listens_for(engine.sync_engine, "begin")
    def _begin_sqlite_transaction(connection):
        # SQLite has no SELECT FOR UPDATE. Reserve its writer lock before reads
        # so concurrent requests and the worker cannot update from stale state.
        connection.exec_driver_sql("BEGIN IMMEDIATE")


SessionLocal = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
    autoflush=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a transactional session."""
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
