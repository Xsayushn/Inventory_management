"""Request, order, signed QR token, dispatch, and delivery confirmation ORM models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utcnow

if TYPE_CHECKING:
    from app.models.inventory import Component
    from app.models.user import User


class ComponentRequest(Base):
    """Client-submitted component request prior to worker approval/rejection."""

    __tablename__ = "component_requests"
    __table_args__ = (
        CheckConstraint("requested_quantity > 0", name="ck_request_qty_pos"),
        CheckConstraint(
            "approved_quantity IS NULL OR approved_quantity > 0",
            name="ck_request_approved_qty_pos",
        ),
        CheckConstraint(
            "request_type IN ('ISSUE', 'RETURN')",
            name="ck_request_type_valid",
        ),
        CheckConstraint(
            "(request_type = 'RETURN' AND return_of_order_id IS NOT NULL) OR "
            "(request_type = 'ISSUE' AND return_of_order_id IS NULL)",
            name="ck_request_return_reference",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    request_number: Mapped[str] = mapped_column(
        String(40), unique=True, nullable=False, index=True
    )
    client_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    component_id: Mapped[int] = mapped_column(
        ForeignKey("components.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    request_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="ISSUE", index=True
    )
    return_of_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    requested_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    purpose: Mapped[str] = mapped_column(String(255), nullable=False)
    project_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Request lifecycle status: PENDING, APPROVED, REJECTED, CANCELLED
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    reviewed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    client: Mapped[User] = relationship("User", foreign_keys=[client_id], lazy="joined")
    reviewer: Mapped[User | None] = relationship("User", foreign_keys=[reviewed_by], lazy="joined")
    component: Mapped[Component] = relationship("Component", lazy="joined")
    order: Mapped[Order | None] = relationship(
        "Order",
        back_populates="request",
        foreign_keys="Order.request_id",
        uselist=False,
    )
    return_of_order: Mapped[Order | None] = relationship(
        "Order", foreign_keys=[return_of_order_id], lazy="joined"
    )


class Order(Base):
    """Approved fulfillment order separating order, dispatch, and confirmation statuses."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("approved_quantity > 0", name="ck_order_approved_qty_pos"),
        CheckConstraint(
            "dispatched_quantity IS NULL OR dispatched_quantity > 0",
            name="ck_order_dispatched_qty_pos",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("component_requests.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
        index=True,
    )
    client_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    worker_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    component_id: Mapped[int] = mapped_column(
        ForeignKey("components.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    dispatched_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Explicit status separation per Section 7
    # order_status: APPROVED | DISPATCHED | COMPLETED | CANCELLED
    order_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="APPROVED", index=True
    )
    # dispatch_status: PENDING | DISPATCHED | PARTIAL_DISPATCHED | CANCELLED
    dispatch_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING", index=True
    )
    # confirmation_status: PENDING | CONFIRMED | RETURNED
    confirmation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING", index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    approved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    request: Mapped[ComponentRequest] = relationship(
        "ComponentRequest", back_populates="order", foreign_keys=[request_id]
    )
    client: Mapped[User] = relationship("User", foreign_keys=[client_id], lazy="joined")
    worker: Mapped[User] = relationship("User", foreign_keys=[worker_id], lazy="joined")
    component: Mapped[Component] = relationship("Component", lazy="joined")
    qr_tokens: Mapped[list[QRToken]] = relationship("QRToken", back_populates="order")
    dispatch_record: Mapped[DispatchRecord | None] = relationship(
        "DispatchRecord", back_populates="order", uselist=False, lazy="joined"
    )
    delivery_confirmation: Mapped[DeliveryConfirmation | None] = relationship(
        "DeliveryConfirmation", back_populates="order", uselist=False, lazy="joined"
    )


class QRToken(Base):
    """Digitally signed QR token bound uniquely to one order."""

    __tablename__ = "qr_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    token_uuid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nonce: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    signed_token: Mapped[str] = mapped_column(Text, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispatch_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    delivery_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    order: Mapped[Order] = relationship("Order", back_populates="qr_tokens")


class DispatchRecord(Base):
    """Handover record created when the client scans the worker's QR."""

    __tablename__ = "dispatch_records"
    __table_args__ = (CheckConstraint("dispatched_quantity > 0", name="ck_dispatch_qty_pos"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True, nullable=False, index=True
    )
    qr_token_id: Mapped[int] = mapped_column(
        ForeignKey("qr_tokens.id", ondelete="RESTRICT"), nullable=False
    )
    worker_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    dispatched_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    dispatch_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="DISPATCHED"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    device_transaction_id: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )
    synced_from_offline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    order: Mapped[Order] = relationship("Order", back_populates="dispatch_record")
    worker: Mapped[User] = relationship("User", foreign_keys=[worker_id], lazy="joined")


class DeliveryConfirmation(Base):
    """Receipt confirmation logged when client scans QR and confirms delivery."""

    __tablename__ = "delivery_confirmations"
    __table_args__ = (
        CheckConstraint("confirmed_quantity > 0", name="ck_delivery_confirm_qty_pos"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), unique=True, nullable=False, index=True
    )
    qr_token_id: Mapped[int] = mapped_column(
        ForeignKey("qr_tokens.id", ondelete="RESTRICT"), nullable=False
    )
    client_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    confirmed_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    confirmed_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    confirmation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="CONFIRMED"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    device_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    device_transaction_id: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    synced_from_offline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    order: Mapped[Order] = relationship("Order", back_populates="delivery_confirmation")
    client: Mapped[User] = relationship("User", foreign_keys=[client_id], lazy="joined")
    confirmed_by: Mapped[User] = relationship(
        "User", foreign_keys=[confirmed_by_user_id], lazy="joined"
    )
