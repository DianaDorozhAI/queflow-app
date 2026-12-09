"""Core domain: workspace, member, product, product area, task type."""

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk

MEMBER_KINDS = ("human", "agent")
ASSIGNEE_KINDS = ("human", "agent", "any")


class Workspace(Base, TimestampMixin):
    __tablename__ = "workspace"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    crm_stages: Mapped[list[dict[str, str | None]] | None] = mapped_column(JSONB(none_as_null=True))
    github_license: Mapped[str | None] = mapped_column(Text)

    members: Mapped[list["Member"]] = relationship(back_populates="workspace")
    products: Mapped[list["Product"]] = relationship(back_populates="workspace")


class Member(Base, TimestampMixin):
    __tablename__ = "member"
    __table_args__ = (
        CheckConstraint(f"kind in {MEMBER_KINDS}", name="ck_member_kind"),
        UniqueConstraint("workspace_id", "email", name="uq_member_workspace_email"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="human")
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    # Humans only:
    email: Mapped[str | None] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    workspace: Mapped["Workspace"] = relationship(back_populates="members")


class Product(Base, TimestampMixin):
    __tablename__ = "product"

    id: Mapped[uuid.UUID] = uuid_pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspace.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Human names for each tree depth, top-down (e.g. ["Module","Page","Component"]).
    area_levels: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    workspace: Mapped["Workspace"] = relationship(back_populates="products")
    areas: Mapped[list["ProductArea"]] = relationship(back_populates="product")
    task_types: Mapped[list["TaskType"]] = relationship(back_populates="product")


class ProductArea(Base, TimestampMixin):
    __tablename__ = "product_area"

    id: Mapped[uuid.UUID] = uuid_pk()
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product_area.id", ondelete="CASCADE"), index=True
    )
    level_name: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Materialized path for fast subtree queries, e.g. "Analytics / Dashboard / KPI cards".
    path: Mapped[str | None] = mapped_column(Text)

    product: Mapped["Product"] = relationship(back_populates="areas")


class TaskType(Base, TimestampMixin):
    __tablename__ = "task_type"
    __table_args__ = (
        CheckConstraint(
            f"default_assignee_kind in {ASSIGNEE_KINDS}", name="ck_task_type_assignee_kind"
        ),
        UniqueConstraint("product_id", "key", name="uq_task_type_product_key"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)  # e.g. "bug"
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    default_assignee_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="any")
    # Field definitions (validated against config/product-structure.schema.json).
    create_fields: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    detail_fields: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    product: Mapped["Product"] = relationship(back_populates="task_types")
