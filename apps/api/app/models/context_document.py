from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID as UUIDColumn
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, uuid_pk


class ContextDocument(Base, TimestampMixin):
    __tablename__ = "context_document"

    id: Mapped[UUID] = uuid_pk()
    product_id: Mapped[UUID] = mapped_column(
        UUIDColumn(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), index=True,
    )
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(Integer)
    file_url: Mapped[str] = mapped_column(String(160))
    tags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    use_for_ai: Mapped[bool] = mapped_column(Boolean, default=False)
