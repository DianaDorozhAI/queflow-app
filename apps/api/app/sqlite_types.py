"""SQLite DDL adapters for the ORM's PostgreSQL types."""

from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb(element, compiler, **kwargs):
    return "JSON"


@compiles(UUID, "sqlite")
def _compile_uuid(element, compiler, **kwargs):
    return "CHAR(32)"
