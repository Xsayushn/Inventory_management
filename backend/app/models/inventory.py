"""Component master catalogue, live inventory balances, and movement ledger models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utcnow

if TYPE_CHECKING:
    from app.models.order import Order
    from app.models.user import User


class Component(Base):
    """Master spare part / component catalog item."""

    __tablename__ = "components"
    __table_args__ = (
        CheckConstraint("minimum_stock_threshold >= 0", name="ck_component_min_threshold_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    component_code: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    part_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sap_part_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    new_part_code: Mapped[str | None] = mapped_column(String(160), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    category: Mapped[str] = mapped_column(
        String(120), nullable=False, default="General", index=True
    )
    machine_line: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_of_measurement: Mapped[str] = mapped_column(String(32), nullable=False, default="PCS")
    storage_location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    supplier_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    minimum_stock_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    inventory: Mapped[Inventory] = relationship(
        "Inventory",
        back_populates="component",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="joined",
    )
    creator: Mapped[User | None] = relationship("User", foreign_keys=[created_by])


class Inventory(Base):
    """Real-time stock balances for each component with DB-level balance invariant."""

    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint("total_stock >= 0", name="ck_inventory_total_nonneg"),
        CheckConstraint("available_stock >= 0", name="ck_inventory_available_nonneg"),
        CheckConstraint("reserved_stock >= 0", name="ck_inventory_reserved_nonneg"),
        CheckConstraint(
            "total_stock = available_stock + reserved_stock",
            name="ck_inventory_stock_balance",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    component_id: Mapped[int] = mapped_column(
        ForeignKey("components.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    total_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    component: Mapped[Component] = relationship("Component", back_populates="inventory")


class InventoryTransaction(Base):
    """Immutable stock movement ledger capturing every delta and before/after snapshot."""

    __tablename__ = "inventory_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    component_id: Mapped[int] = mapped_column(
        ForeignKey("components.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True
    )
    performed_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    transaction_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    available_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    total_before: Mapped[int] = mapped_column(Integer, nullable=False)
    total_after: Mapped[int] = mapped_column(Integer, nullable=False)
    available_before: Mapped[int] = mapped_column(Integer, nullable=False)
    available_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_before: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    component: Mapped[Component] = relationship("Component", lazy="joined")
    order: Mapped[Order | None] = relationship("Order", lazy="joined")
    actor: Mapped[User] = relationship("User", foreign_keys=[performed_by], lazy="joined")
