"""Shared atomic stock ledger, audit log, and notification services."""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import (
    AuditLog,
    Component,
    Inventory,
    InventoryTransaction,
    Notification,
    User,
)
from app.services.realtime import realtime_manager


def record_audit_log(
    db: Session,
    *,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """Append an immutable entry to audit_logs."""
    log = AuditLog(
        actor_user_id=actor.id if actor is not None else None,
        actor_email=actor.email if actor is not None else None,
        actor_role=actor.role.name if actor is not None else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        reason=reason,
        details_json=json.dumps(details, default=str) if details is not None else None,
        ip_address=ip_address,
    )
    db.add(log)
    return log


def create_notification(
    db: Session,
    *,
    notification_type: str,
    title: str,
    message: str,
    user_id: int | None = None,
    target_role: str | None = None,
    related_entity_type: str | None = None,
    related_entity_id: int | None = None,
) -> Notification:
    """Create a notification record and broadcast over WebSocket."""
    note = Notification(
        user_id=user_id,
        target_role=target_role,
        notification_type=notification_type,
        title=title,
        message=message,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
    )
    db.add(note)
    realtime_manager.publish_from_sync(
        event_type=notification_type,
        title=title,
        message=message,
        entity_type=related_entity_type,
        entity_id=related_entity_id,
        target_user_id=user_id,
        target_roles=[target_role] if target_role else None,
    )
    return note


def check_and_emit_low_stock_alerts(
    db: Session,
    *,
    component: Component,
    inventory: Inventory,
) -> None:
    """Emit LOW_STOCK_ALERT notifications to workers/admins when available <= threshold."""
    if inventory.available_stock > component.minimum_stock_threshold:
        return

    for role_name in ("worker", "admin"):
        existing_unread = db.scalar(
            select(Notification).where(
                Notification.target_role == role_name,
                Notification.notification_type == "LOW_STOCK_ALERT",
                Notification.related_entity_type == "component",
                Notification.related_entity_id == component.id,
                Notification.is_read.is_(False),
            )
        )
        if existing_unread is not None:
            existing_unread.message = (
                f"{component.component_code} ({component.name}) is low on stock: "
                f"{inventory.available_stock} available "
                f"(threshold: {component.minimum_stock_threshold})."
            )
            continue
        create_notification(
            db,
            notification_type="LOW_STOCK_ALERT",
            title=f"Low Stock Alert: {component.name}",
            message=(
                f"{component.component_code} has {inventory.available_stock} "
                f"{component.unit_of_measurement} available "
                f"(minimum threshold: {component.minimum_stock_threshold})."
            ),
            target_role=role_name,
            related_entity_type="component",
            related_entity_id=component.id,
        )


def apply_stock_movement(
    db: Session,
    *,
    component: Component,
    inventory: Inventory,
    actor: User,
    transaction_type: str,
    available_delta: int,
    reserved_delta: int,
    reason: str,
    order_id: int | None = None,
    reference_id: str | None = None,
) -> InventoryTransaction:
    """Apply an invariant-safe inventory balance mutation and write an immutable ledger row."""
    total_before = inventory.total_stock
    available_before = inventory.available_stock
    reserved_before = inventory.reserved_stock

    available_after = available_before + available_delta
    reserved_after = reserved_before + reserved_delta
    total_after = available_after + reserved_after

    if available_after < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient available stock for {component.component_code} ({component.name}): "
                f"available={available_before}, requested change={available_delta}."
            ),
        )
    if reserved_after < 0 or total_after < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Invalid stock state transition for {component.component_code}: "
                f"would result in reserved={reserved_after}, total={total_after}."
            ),
        )

    inventory.available_stock = available_after
    inventory.reserved_stock = reserved_after
    inventory.total_stock = total_after
    inventory.version += 1
    inventory.last_updated_at = utcnow()

    tx = InventoryTransaction(
        component_id=component.id,
        order_id=order_id,
        performed_by=actor.id,
        transaction_type=transaction_type,
        quantity_delta=total_after - total_before,
        available_delta=available_delta,
        reserved_delta=reserved_delta,
        total_before=total_before,
        total_after=total_after,
        available_before=available_before,
        available_after=available_after,
        reserved_before=reserved_before,
        reserved_after=reserved_after,
        reason=reason,
        reference_id=reference_id,
    )
    db.add(tx)

    if available_delta < 0:
        check_and_emit_low_stock_alerts(db, component=component, inventory=inventory)

    realtime_manager.publish_from_sync(
        event_type="STOCK_UPDATED",
        title="Inventory Updated",
        message=(
            f"{component.component_code}: available={available_after}, "
            f"reserved={reserved_after}"
        ),
        entity_type="component",
        entity_id=component.id,
        data={
            "component_id": component.id,
            "component_code": component.component_code,
            "total_stock": total_after,
            "available_stock": available_after,
            "reserved_stock": reserved_after,
        },
    )
    return tx
