"""Analytics KPIs, audit logs, notifications, and live WebSocket streaming endpoints."""

from __future__ import annotations

from datetime import datetime

import jwt
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import SessionLocal, get_db
from app.core.security import decode_access_token, utcnow
from app.models import AuditLog, Component, ComponentRequest, Inventory, Notification, Order, User
from app.schemas.reports import (
    AuditLogOut,
    CategoryBreakdownOut,
    DashboardAnalyticsOut,
    LowStockItemOut,
    NotificationOut,
)
from app.services.realtime import realtime_manager

router = APIRouter(tags=["Analytics, Audit Logs, Notifications & WebSocket"])


@router.get("/analytics/dashboard", response_model=DashboardAnalyticsOut)
def get_dashboard_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardAnalyticsOut:
    """Return operational KPIs, order stage counts, low-stock alerts, and category breakdown."""
    active_components = db.scalars(
        select(Component)
        .join(Inventory, Component.id == Inventory.component_id)
        .where(Component.is_active.is_(True))
    ).all()

    total_units = 0
    available_units = 0
    reserved_units = 0

    low_stock_items: list[LowStockItemOut] = []
    category_stats: dict[str, dict[str, int]] = {}
    for c in active_components:
        inv: Inventory | None = c.inventory
        avail = inv.available_stock if inv is not None else 0
        tot = inv.total_stock if inv is not None else 0
        res = inv.reserved_stock if inv is not None else 0
        total_units += tot
        available_units += avail
        reserved_units += res
        if avail <= c.minimum_stock_threshold:
            low_stock_items.append(
                LowStockItemOut(
                    component_id=c.id,
                    component_code=c.component_code,
                    name=c.name,
                    category=c.category,
                    available_stock=avail,
                    reserved_stock=res,
                    minimum_stock_threshold=c.minimum_stock_threshold,
                    storage_location=c.storage_location,
                )
            )
        bucket = category_stats.setdefault(
            c.category, {"component_count": 0, "total_units": 0, "available_units": 0}
        )
        bucket["component_count"] += 1
        bucket["total_units"] += tot
        bucket["available_units"] += avail

    is_client = current_user.role.name == "client"

    req_pending_q = select(func.count(ComponentRequest.id)).where(
        ComponentRequest.status == "PENDING"
    )
    req_rejected_q = select(func.count(ComponentRequest.id)).where(
        ComponentRequest.status == "REJECTED"
    )
    ord_approved_q = select(func.count(Order.id)).where(Order.order_status == "APPROVED")
    ord_dispatched_q = select(func.count(Order.id)).where(Order.order_status == "DISPATCHED")
    ord_completed_q = select(func.count(Order.id)).where(Order.order_status == "COMPLETED")
    ord_cancelled_q = select(func.count(Order.id)).where(Order.order_status == "CANCELLED")

    if is_client:
        req_pending_q = req_pending_q.where(ComponentRequest.client_id == current_user.id)
        req_rejected_q = req_rejected_q.where(ComponentRequest.client_id == current_user.id)
        ord_approved_q = ord_approved_q.where(Order.client_id == current_user.id)
        ord_dispatched_q = ord_dispatched_q.where(Order.client_id == current_user.id)
        ord_completed_q = ord_completed_q.where(Order.client_id == current_user.id)
        ord_cancelled_q = ord_cancelled_q.where(Order.client_id == current_user.id)

    category_breakdown = [
        CategoryBreakdownOut(category=cat, **vals)
        for cat, vals in sorted(category_stats.items(), key=lambda kv: kv[0])
    ]

    return DashboardAnalyticsOut(
        total_components=len(active_components),
        total_stock_units=total_units,
        available_stock_units=available_units,
        reserved_stock_units=reserved_units,
        low_stock_count=len(low_stock_items),
        pending_requests_count=db.scalar(req_pending_q) or 0,
        approved_orders_count=db.scalar(ord_approved_q) or 0,
        dispatched_orders_count=db.scalar(ord_dispatched_q) or 0,
        completed_deliveries_count=db.scalar(ord_completed_q) or 0,
        rejected_requests_count=db.scalar(req_rejected_q) or 0,
        cancelled_orders_count=db.scalar(ord_cancelled_q) or 0,
        low_stock_items=sorted(low_stock_items, key=lambda x: x.available_stock),
        category_breakdown=category_breakdown,
    )


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    actor_user_id: int | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    """Retrieve immutable security and administrative audit logs."""
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action.strip())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type.strip())
    if actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditLog.created_at <= date_to)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                AuditLog.actor_email.ilike(term),
                AuditLog.action.ilike(term),
                AuditLog.reason.ilike(term),
                AuditLog.details_json.ilike(term),
            )
        )

    rows = db.scalars(
        stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)
    ).all()
    return [AuditLogOut.model_validate(row) for row in rows]


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationOut]:
    """List notifications addressed to the signed-in user or their role."""
    stmt = select(Notification).where(
        or_(
            Notification.user_id == current_user.id,
            Notification.target_role == current_user.role.name,
        )
    )
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = db.scalars(
        stmt.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)
    ).all()
    return [NotificationOut.model_validate(r) for r in rows]


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationOut:
    """Mark a single user/role notification as read."""
    note = db.scalar(select(Notification).where(Notification.id == notification_id))
    if note is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found."
        )
    if note.user_id is not None and note.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")
    if note.target_role is not None and note.target_role != current_user.role.name:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied.")

    note.is_read = True
    note.read_at = utcnow()
    db.commit()
    db.refresh(note)
    return NotificationOut.model_validate(note)


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Mark all accessible unread notifications as read."""
    notes = db.scalars(
        select(Notification).where(
            Notification.is_read.is_(False),
            or_(
                Notification.user_id == current_user.id,
                Notification.target_role == current_user.role.name,
            ),
        )
    ).all()
    now = utcnow()
    for note in notes:
        note.is_read = True
        note.read_at = now
    db.commit()
    return {"marked_read": len(notes)}


@router.websocket("/ws")
async def websocket_events_endpoint(
    websocket: WebSocket,
) -> None:
    """Authenticate from WebSocket subprotocols to keep JWTs out of access-log URLs."""
    protocols = [
        value.strip()
        for value in websocket.headers.get("sec-websocket-protocol", "").split(",")
    ]
    if len(protocols) < 2 or protocols[0] != "bearer":
        await websocket.close(code=1008)
        return
    token = protocols[1]
    if not token:
        await websocket.close(code=1008)
        return

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        await websocket.close(code=1008)
        return

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.id == user_id))
        if user is None or not user.is_active:
            await websocket.close(code=1008)
            return
        user_role = user.role.name

    await realtime_manager.connect(
        websocket, user_id=user_id, role=user_role, subprotocol="bearer"
    )
    try:
        while True:
            # Keep connection alive; ignore client heartbeat pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        realtime_manager.disconnect(websocket)
