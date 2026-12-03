"""Orders, signed QR image rendering/verification, dispatch, delivery confirmation, and sync."""

from __future__ import annotations

import io
from datetime import datetime

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.core.database import get_db
from app.models import Component, OfflineSyncLog, Order, QRToken, User
from app.schemas.order import (
    DeliveryConfirmPayload,
    DispatchPayload,
    OfflineSyncBatchRequest,
    OfflineSyncBatchResponse,
    OfflineSyncLogOut,
    OrderCancelPayload,
    OrderOut,
    QRVerifyRequest,
    QRVerifyResponse,
)
from app.services.order_service import (
    cancel_order_tx,
    confirm_delivery_tx,
    dispatch_order_tx,
    order_to_out,
    process_offline_sync_batch,
    verify_qr_for_user,
)

router = APIRouter(tags=["Orders, QR & Offline Sync"])


@router.get("/orders", response_model=list[OrderOut])
def list_orders(
    order_status: str | None = Query(default=None),
    dispatch_status: str | None = Query(default=None),
    confirmation_status: str | None = Query(default=None),
    component_id: int | None = Query(default=None),
    worker_id: int | None = Query(default=None),
    client_id: int | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    """List orders with role-aware visibility and multi-dimensional filtering."""
    stmt = select(Order)
    if current_user.role.name == "client":
        stmt = stmt.where(Order.client_id == current_user.id)
    elif client_id is not None:
        stmt = stmt.where(Order.client_id == client_id)

    if worker_id is not None:
        stmt = stmt.where(Order.worker_id == worker_id)
    if component_id is not None:
        stmt = stmt.where(Order.component_id == component_id)
    if order_status:
        stmt = stmt.where(Order.order_status == order_status.strip().upper())
    if dispatch_status:
        stmt = stmt.where(Order.dispatch_status == dispatch_status.strip().upper())
    if confirmation_status:
        stmt = stmt.where(Order.confirmation_status == confirmation_status.strip().upper())
    if date_from:
        stmt = stmt.where(Order.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Order.created_at <= date_to)

    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.join(Component, Component.id == Order.component_id).where(
            or_(
                Order.order_number.ilike(term),
                Component.component_code.ilike(term),
                Component.name.ilike(term),
            )
        )

    orders = db.scalars(stmt.order_by(Order.created_at.desc(), Order.id.desc())).all()
    return [order_to_out(o) for o in orders]


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Get a single order enforcing strict client ownership isolation."""
    order = db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if current_user.role.name == "client" and order.client_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied: order belongs to another client.",
        )
    return order_to_out(order)


@router.get("/orders/{order_id}/qr")
def download_order_qr_image(
    order_id: int,
    image_format: str = Query(default="png", alias="format"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Render and return the signed QR code image (PNG or SVG) for printing/download."""
    order = db.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if current_user.role.name == "client" and order.client_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied: order belongs to another client.",
        )

    qr_row = db.scalar(
        select(QRToken)
        .where(
            QRToken.order_id == order.id,
            QRToken.is_active.is_(True),
            QRToken.is_revoked.is_(False),
        )
        .order_by(QRToken.id.desc())
    )
    if qr_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active QR token found for this order.",
        )

    qr_obj = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr_obj.add_data(qr_row.signed_token)
    qr_obj.make(fit=True)

    fmt = image_format.strip().lower()
    if fmt == "svg":
        img_svg = qr_obj.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img_svg.save(buf)
        return Response(
            content=buf.getvalue(),
            media_type="image/svg+xml",
            headers={
                "Content-Disposition": f'inline; filename="{order.order_number}_qr.svg"',
                "Cache-Control": "no-store",
            },
        )

    img_png = qr_obj.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img_png.save(buf, format="PNG")
    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={
            "Content-Disposition": f'inline; filename="{order.order_number}_qr.png"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/qr/verify", response_model=QRVerifyResponse)
def verify_scanned_qr(
    payload: QRVerifyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> QRVerifyResponse:
    """Cryptographically verify a scanned QR code and validate order eligibility."""
    return verify_qr_for_user(
        db,
        qr_token_str=payload.qr_token,
        current_user=current_user,
        ip_address=get_client_ip(request),
    )


@router.post("/orders/{order_id}/dispatch", response_model=OrderOut)
def dispatch_order(
    order_id: int,
    payload: DispatchPayload,
    request: Request,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Retain admin-only dispatch for legacy orders; workers no longer scan to dispatch."""
    order = dispatch_order_tx(
        db,
        order_id=order_id,
        actor=admin_user,
        payload=payload,
        synced_from_offline=False,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(order)
    return order_to_out(order)


@router.post("/orders/{order_id}/confirm-delivery", response_model=OrderOut)
def confirm_order_delivery(
    order_id: int,
    payload: DeliveryConfirmPayload,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Scan/validate QR code and confirm receipt of dispatched components."""
    order = confirm_delivery_tx(
        db,
        order_id=order_id,
        actor=current_user,
        payload=payload,
        synced_from_offline=False,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(order)
    return order_to_out(order)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_or_return_order(
    order_id: int,
    payload: OrderCancelPayload,
    request: Request,
    worker_user: User = Depends(require_roles("worker", "admin")),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Cancel an approved order; delivered stock returns through a linked client request."""
    order = cancel_order_tx(
        db,
        order_id=order_id,
        actor=worker_user,
        payload=payload,
        ip_address=get_client_ip(request),
    )
    return order_to_out(order)


@router.post("/sync/events", response_model=OfflineSyncBatchResponse)
def sync_offline_events(
    payload: OfflineSyncBatchRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OfflineSyncBatchResponse:
    """Idempotently replay queued offline IndexedDB events onto PostgreSQL."""
    return process_offline_sync_batch(
        db,
        batch=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )


@router.get("/sync/logs", response_model=list[OfflineSyncLogOut])
def list_sync_logs(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OfflineSyncLogOut]:
    """List persisted offline synchronization logs for auditing and visibility."""
    stmt = select(OfflineSyncLog)
    if current_user.role.name == "client":
        stmt = stmt.where(OfflineSyncLog.user_id == current_user.id)
    logs = db.scalars(
        stmt.order_by(OfflineSyncLog.synced_at.desc(), OfflineSyncLog.id.desc()).limit(limit)
    ).all()
    return [
        OfflineSyncLogOut(
            id=log.id,
            client_transaction_uuid=log.client_transaction_uuid,
            user_id=log.user_id,
            user_name=log.user.full_name,
            device_id=log.device_id,
            event_type=log.event_type,
            order_id=log.order_id,
            qr_token_uuid=log.qr_token_uuid,
            sync_status=log.sync_status,
            error_message=log.error_message,
            client_timestamp=log.client_timestamp,
            synced_at=log.synced_at,
        )
        for log in logs
    ]
