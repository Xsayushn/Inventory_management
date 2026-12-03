"""Component request creation, filtering, approval, and rejection endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.core.database import get_db
from app.core.security import utcnow
from app.models import Component, ComponentRequest, Order, User
from app.schemas.order import (
    ApproveRequestPayload,
    ComponentRequestCreate,
    ComponentRequestOut,
    OrderOut,
    RejectRequestPayload,
)
from app.services.audit_service import create_notification, record_audit_log
from app.services.order_service import (
    approve_request_and_issue_qr,
    order_to_out,
    reject_request,
    request_to_out,
)
from app.services.realtime import realtime_manager

router = APIRouter(prefix="/requests", tags=["Component Requests"])


@router.post("", response_model=ComponentRequestOut, status_code=status.HTTP_201_CREATED)
def create_component_request(
    payload: ComponentRequestCreate,
    request: Request,
    current_user: User = Depends(require_roles("client", "admin")),
    db: Session = Depends(get_db),
) -> ComponentRequestOut:
    """Submit a new PENDING component request (unique request_number generated)."""
    comp = db.scalar(select(Component).where(Component.id == payload.component_id))
    if comp is None or not comp.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested component not found or inactive.",
        )

    now = utcnow()
    short_hex = uuid.uuid4().hex[:6].upper()
    req = ComponentRequest(
        request_number=f"REQ-{now.strftime('%Y%m%d')}-{short_hex}",
        client_id=current_user.id,
        component_id=comp.id,
        requested_quantity=payload.requested_quantity,
        purpose=payload.purpose.strip(),
        project_name=payload.project_name.strip() if payload.project_name else None,
        remarks=payload.remarks.strip() if payload.remarks else None,
        status="PENDING",
    )
    db.add(req)
    db.flush()

    for target_role in ("worker", "admin"):
        create_notification(
            db,
            target_role=target_role,
            notification_type="NEW_REQUEST",
            title=f"New Request: {req.request_number}",
            message=(
                f"{current_user.full_name} requested {req.requested_quantity} "
                f"{comp.unit_of_measurement} of {comp.name} ({comp.component_code})."
            ),
            related_entity_type="request",
            related_entity_id=req.id,
        )

    record_audit_log(
        db,
        actor=current_user,
        action="REQUEST_CREATE",
        entity_type="request",
        entity_id=req.id,
        reason=req.purpose,
        details={
            "request_number": req.request_number,
            "component_code": comp.component_code,
            "requested_quantity": req.requested_quantity,
        },
        ip_address=get_client_ip(request),
    )
    realtime_manager.publish_from_sync(
        event_type="REQUEST_CREATED",
        title="New Component Request",
        message=f"{req.request_number}: {req.requested_quantity} x {comp.component_code}",
        entity_type="request",
        entity_id=req.id,
    )
    db.commit()
    db.refresh(req)
    return request_to_out(req)


@router.get("", response_model=list[ComponentRequestOut])
def list_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    component_id: int | None = Query(default=None),
    client_id: int | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ComponentRequestOut]:
    """List component requests scoped strictly by role (clients see only their own)."""
    stmt = select(ComponentRequest).outerjoin(Order, Order.request_id == ComponentRequest.id)

    if current_user.role.name == "client":
        stmt = stmt.where(ComponentRequest.client_id == current_user.id)
    elif client_id is not None:
        stmt = stmt.where(ComponentRequest.client_id == client_id)

    if component_id is not None:
        stmt = stmt.where(ComponentRequest.component_id == component_id)
    if date_from is not None:
        stmt = stmt.where(ComponentRequest.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(ComponentRequest.created_at <= date_to)

    if status_filter:
        normalized = status_filter.strip().upper()
        if normalized in ("DISPATCHED", "COMPLETED"):
            stmt = stmt.where(Order.order_status == normalized)
        elif normalized == "APPROVED":
            stmt = stmt.where(ComponentRequest.status == "APPROVED")
        else:
            stmt = stmt.where(ComponentRequest.status == normalized)

    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.join(Component, Component.id == ComponentRequest.component_id).where(
            or_(
                ComponentRequest.request_number.ilike(term),
                ComponentRequest.purpose.ilike(term),
                Component.component_code.ilike(term),
                Component.name.ilike(term),
            )
        )

    rows = db.scalars(
        stmt.order_by(ComponentRequest.created_at.desc(), ComponentRequest.id.desc())
    ).all()
    return [request_to_out(r) for r in rows]


@router.post("/{request_id}/approve", response_model=OrderOut)
def approve_component_request(
    request_id: int,
    payload: ApproveRequestPayload = ApproveRequestPayload(),
    request: Request = None,  # type: ignore[assignment]
    worker_user: User = Depends(require_roles("worker", "admin")),
    db: Session = Depends(get_db),
) -> OrderOut:
    """Worker/Admin approves a request, reserves stock, creates Order + ES256 QR token."""
    ip = get_client_ip(request) if request is not None else None
    order = approve_request_and_issue_qr(
        db,
        request_id=request_id,
        worker=worker_user,
        payload=payload,
        ip_address=ip,
    )
    return order_to_out(order)


@router.post("/{request_id}/reject", response_model=ComponentRequestOut)
def reject_component_request(
    request_id: int,
    payload: RejectRequestPayload,
    request: Request,
    worker_user: User = Depends(require_roles("worker", "admin")),
    db: Session = Depends(get_db),
) -> ComponentRequestOut:
    """Worker/Admin rejects a pending component request with a mandatory reason."""
    req = reject_request(
        db,
        request_id=request_id,
        worker=worker_user,
        payload=payload,
        ip_address=get_client_ip(request),
    )
    return request_to_out(req)
