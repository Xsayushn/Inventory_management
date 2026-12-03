"""Order approval, QR token verification, dispatch, delivery confirmation, and sync services."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any, Literal, cast

import jwt
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_signed_qr_token, utcnow, verify_signed_qr_token
from app.models import (
    Component,
    ComponentRequest,
    DeliveryConfirmation,
    DispatchRecord,
    Inventory,
    OfflineSyncLog,
    Order,
    QRToken,
    User,
)
from app.schemas.order import (
    ApproveRequestPayload,
    ComponentRequestOut,
    DeliveryConfirmationOut,
    DeliveryConfirmPayload,
    DispatchPayload,
    DispatchRecordOut,
    OfflineSyncBatchRequest,
    OfflineSyncBatchResponse,
    OfflineSyncEventInput,
    OfflineSyncEventResult,
    OrderCancelPayload,
    OrderOut,
    QRTokenOut,
    QRVerifyResponse,
    RejectRequestPayload,
)
from app.services.audit_service import (
    apply_stock_movement,
    create_notification,
    record_audit_log,
)
from app.services.realtime import realtime_manager


def order_to_out(order: Order) -> OrderOut:
    """Serialize an Order ORM entity including active QR, dispatch, and confirmation details."""
    active_qr: QRToken | None = None
    for token in sorted(order.qr_tokens, key=lambda t: t.id, reverse=True):
        if token.is_active and not token.is_revoked:
            active_qr = token
            break

    qr_out = QRTokenOut.model_validate(active_qr) if active_qr is not None else None

    dispatch_out: DispatchRecordOut | None = None
    if order.dispatch_record is not None:
        dr = order.dispatch_record
        dispatch_out = DispatchRecordOut(
            id=dr.id,
            order_id=dr.order_id,
            worker_id=dr.worker_id,
            worker_name=dr.worker.full_name,
            dispatched_quantity=dr.dispatched_quantity,
            dispatch_status=dr.dispatch_status,
            notes=dr.notes,
            device_id=dr.device_id,
            device_transaction_id=dr.device_transaction_id,
            synced_from_offline=dr.synced_from_offline,
            dispatched_at=dr.dispatched_at,
            recorded_at=dr.recorded_at,
        )

    confirm_out: DeliveryConfirmationOut | None = None
    if order.delivery_confirmation is not None:
        dc = order.delivery_confirmation
        confirm_out = DeliveryConfirmationOut(
            id=dc.id,
            order_id=dc.order_id,
            client_id=dc.client_id,
            client_name=dc.client.full_name,
            confirmed_by_user_id=dc.confirmed_by_user_id,
            confirmed_by_name=dc.confirmed_by.full_name,
            confirmed_quantity=dc.confirmed_quantity,
            confirmation_status=dc.confirmation_status,
            notes=dc.notes,
            device_id=dc.device_id,
            device_transaction_id=dc.device_transaction_id,
            synced_from_offline=dc.synced_from_offline,
            confirmed_at=dc.confirmed_at,
            recorded_at=dc.recorded_at,
        )

    return OrderOut(
        id=order.id,
        order_number=order.order_number,
        request_id=order.request_id,
        request_number=order.request.request_number,
        request_type=cast(Literal["ISSUE", "RETURN"], order.request.request_type),
        return_of_order_id=order.request.return_of_order_id,
        return_of_order_number=(
            order.request.return_of_order.order_number
            if order.request.return_of_order is not None
            else None
        ),
        client_id=order.client_id,
        client_name=order.client.full_name,
        worker_id=order.worker_id,
        worker_name=order.worker.full_name,
        component_id=order.component_id,
        component_code=order.component.component_code,
        component_name=order.component.name,
        unit_of_measurement=order.component.unit_of_measurement,
        storage_location=order.component.storage_location,
        requested_quantity=order.requested_quantity,
        approved_quantity=order.approved_quantity,
        dispatched_quantity=order.dispatched_quantity,
        order_status=order.order_status,
        dispatch_status=order.dispatch_status,
        confirmation_status=order.confirmation_status,
        purpose=order.request.purpose,
        project_name=order.request.project_name,
        created_at=order.created_at,
        approved_at=order.approved_at,
        dispatched_at=order.dispatched_at,
        completed_at=order.completed_at,
        cancelled_at=order.cancelled_at,
        active_qr_token=qr_out,
        dispatch_record=dispatch_out,
        delivery_confirmation=confirm_out,
    )


def request_to_out(req: ComponentRequest) -> ComponentRequestOut:
    """Serialize a ComponentRequest ORM entity with linked order & live stock data."""
    inv = req.component.inventory
    linked_order = req.order
    return ComponentRequestOut(
        id=req.id,
        request_number=req.request_number,
        client_id=req.client_id,
        client_name=req.client.full_name,
        client_department=req.client.department,
        component_id=req.component_id,
        request_type=cast(Literal["ISSUE", "RETURN"], req.request_type),
        return_of_order_id=req.return_of_order_id,
        return_of_order_number=(
            req.return_of_order.order_number if req.return_of_order is not None else None
        ),
        component_code=req.component.component_code,
        component_name=req.component.name,
        unit_of_measurement=req.component.unit_of_measurement,
        available_stock=inv.available_stock if inv is not None else 0,
        requested_quantity=req.requested_quantity,
        approved_quantity=req.approved_quantity,
        purpose=req.purpose,
        project_name=req.project_name,
        remarks=req.remarks,
        status=req.status,
        reviewed_by=req.reviewed_by,
        reviewer_name=req.reviewer.full_name if req.reviewer is not None else None,
        reviewed_at=req.reviewed_at,
        rejection_reason=req.rejection_reason,
        created_at=req.created_at,
        order_id=linked_order.id if linked_order is not None else None,
        order_number=linked_order.order_number if linked_order is not None else None,
        order_status=linked_order.order_status if linked_order is not None else None,
        dispatch_status=linked_order.dispatch_status if linked_order is not None else None,
        confirmation_status=linked_order.confirmation_status if linked_order is not None else None,
    )


def get_returnable_quantity(
    db: Session,
    original_order: Order,
    *,
    exclude_request_id: int | None = None,
) -> int:
    """Return remaining delivered units not already requested or returned."""
    if (
        original_order.order_status != "COMPLETED"
        or original_order.request.request_type != "ISSUE"
        or original_order.delivery_confirmation is None
    ):
        return 0

    delivered_quantity = original_order.delivery_confirmation.confirmed_quantity
    return_requests = db.scalars(
        select(ComponentRequest).where(
            ComponentRequest.request_type == "RETURN",
            ComponentRequest.return_of_order_id == original_order.id,
            ComponentRequest.status.in_(("PENDING", "APPROVED")),
        )
    ).all()
    already_accounted = 0
    for return_request in return_requests:
        if return_request.id == exclude_request_id:
            continue
        return_order = return_request.order
        if return_order is not None and return_order.order_status == "CANCELLED":
            continue
        if (
            return_order is not None
            and return_order.order_status == "COMPLETED"
            and return_order.delivery_confirmation is not None
        ):
            already_accounted += return_order.delivery_confirmation.confirmed_quantity
        else:
            already_accounted += (
                return_request.approved_quantity or return_request.requested_quantity
            )
    return max(0, delivered_quantity - already_accounted)


def approve_request_and_issue_qr(
    db: Session,
    *,
    request_id: int,
    worker: User,
    payload: ApproveRequestPayload,
    ip_address: str | None = None,
) -> Order:
    """Atomically approve a request, reserve inventory, create order, and issue ES256 QR token."""
    req = db.scalar(
        select(ComponentRequest)
        .where(ComponentRequest.id == request_id)
        .with_for_update(of=ComponentRequest)
    )
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Component request {request_id} not found.",
        )
    if req.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Request {req.request_number} is already {req.status} and cannot be approved.",
        )

    approved_qty = payload.approved_quantity or req.requested_quantity
    if approved_qty > req.requested_quantity:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Approved quantity ({approved_qty}) cannot exceed requested "
                f"quantity ({req.requested_quantity})."
            ),
        )

    component = db.scalar(select(Component).where(Component.id == req.component_id))
    inventory = db.scalar(
        select(Inventory)
        .where(Inventory.component_id == req.component_id)
        .with_for_update(of=Inventory)
    )
    if component is None or inventory is None or not component.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested component is inactive or missing inventory record.",
        )

    if req.request_type == "RETURN":
        original_order = db.scalar(
            select(Order)
            .where(Order.id == req.return_of_order_id)
            .with_for_update(of=Order)
        )
        if (
            original_order is None
            or original_order.client_id != req.client_id
            or original_order.component_id != req.component_id
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Return request is not linked to a matching order for this client.",
            )
        remaining_returnable = get_returnable_quantity(
            db, original_order, exclude_request_id=req.id
        )
        if approved_qty > remaining_returnable:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Only {remaining_returnable} units remain returnable from "
                    f"{original_order.order_number}."
                ),
            )
    elif inventory.available_stock < approved_qty:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient available stock for {component.component_code} ({component.name}): "
                f"approved requested={approved_qty}, available={inventory.available_stock}."
            ),
        )

    now = utcnow()
    req.status = "APPROVED"
    req.approved_quantity = approved_qty
    req.reviewed_by = worker.id
    req.reviewed_at = now

    order_number = f"ORD-{now.year}-{req.id:05d}"
    order = Order(
        order_number=order_number,
        request_id=req.id,
        client_id=req.client_id,
        worker_id=worker.id,
        component_id=component.id,
        requested_quantity=req.requested_quantity,
        approved_quantity=approved_qty,
        order_status="APPROVED",
        dispatch_status="PENDING",
        confirmation_status="PENDING",
        created_at=now,
        approved_at=now,
    )
    db.add(order)
    db.flush()

    if req.request_type == "ISSUE":
        apply_stock_movement(
            db,
            component=component,
            inventory=inventory,
            actor=worker,
            transaction_type="RESERVE",
            available_delta=-approved_qty,
            reserved_delta=approved_qty,
            order_id=order.id,
            reference_id=order.order_number,
            reason=(
                f"Reserved {approved_qty} {component.unit_of_measurement} for approved request "
                f"{req.request_number} -> {order.order_number}"
            ),
        )

    settings = get_settings()
    token_uuid = str(uuid.uuid4())
    nonce = uuid.uuid4().hex
    expires_at = now + timedelta(days=settings.qr_token_ttl_days)
    signed_token, payload_hash = create_signed_qr_token(
        token_uuid=token_uuid,
        nonce=nonce,
        order_id=order.id,
        order_number=order.order_number,
        component_id=component.id,
        component_code=component.component_code,
        component_name=component.name,
        approved_quantity=approved_qty,
        client_id=req.client_id,
        worker_id=worker.id,
        issued_at=now,
        expires_at=expires_at,
    )
    qr_row = QRToken(
        token_uuid=token_uuid,
        order_id=order.id,
        nonce=nonce,
        signed_token=signed_token,
        payload_hash=payload_hash,
        issued_by=worker.id,
        issued_at=now,
        expires_at=expires_at,
        is_active=True,
        is_revoked=False,
    )
    db.add(qr_row)

    create_notification(
        db,
        user_id=req.client_id,
        notification_type="REQUEST_APPROVED",
        title=f"Request Approved: {order.order_number}",
        message=(
            f"Your {req.request_type.lower()} request {req.request_number} for "
            f"{approved_qty} x {component.name} has been approved by "
            f"{worker.full_name}. QR ready for handover."
        ),
        related_entity_type="order",
        related_entity_id=order.id,
    )
    record_audit_log(
        db,
        actor=worker,
        action="REQUEST_APPROVE",
        entity_type="order",
        entity_id=order.id,
        reason=payload.notes or "Approved component request and generated signed QR token",
        details={
            "request_id": req.id,
            "order_number": order.order_number,
            "component_code": component.component_code,
            "approved_quantity": approved_qty,
            "request_type": req.request_type,
            "token_uuid": token_uuid,
        },
        ip_address=ip_address,
    )
    realtime_manager.publish_from_sync(
        event_type="REQUEST_APPROVED",
        title="Order Approved",
        message=f"{order.order_number} approved for {approved_qty} x {component.component_code}",
        entity_type="order",
        entity_id=order.id,
    )

    db.commit()
    db.refresh(order)
    return order


def reject_request(
    db: Session,
    *,
    request_id: int,
    worker: User,
    payload: RejectRequestPayload,
    ip_address: str | None = None,
) -> ComponentRequest:
    """Reject a pending request with mandatory reason and notify the requesting client."""
    req = db.scalar(
        select(ComponentRequest)
        .where(ComponentRequest.id == request_id)
        .with_for_update(of=ComponentRequest)
    )
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Component request {request_id} not found.",
        )
    if req.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Request {req.request_number} is already {req.status}.",
        )

    req.status = "REJECTED"
    req.reviewed_by = worker.id
    req.reviewed_at = utcnow()
    req.rejection_reason = payload.rejection_reason

    create_notification(
        db,
        user_id=req.client_id,
        notification_type="REQUEST_REJECTED",
        title=f"Request Rejected: {req.request_number}",
        message=(
            f"Your request for {req.requested_quantity} x {req.component.name} was rejected: "
            f"{payload.rejection_reason}"
        ),
        related_entity_type="request",
        related_entity_id=req.id,
    )
    record_audit_log(
        db,
        actor=worker,
        action="REQUEST_REJECT",
        entity_type="request",
        entity_id=req.id,
        reason=payload.rejection_reason,
        details={"request_number": req.request_number},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(req)
    return req


def _validate_qr_against_database(
    db: Session,
    *,
    qr_token_str: str,
    actor: User,
    ip_address: str | None = None,
) -> tuple[QRToken, Order, dict[str, Any]]:
    """Verify ECDSA signature, database token status, nonce binding, and expiration."""
    try:
        decoded = verify_signed_qr_token(qr_token_str.strip())
    except jwt.PyJWTError as exc:
        record_audit_log(
            db,
            actor=actor,
            action="QR_INVALID_SCAN",
            entity_type="qr_token",
            entity_id=None,
            reason=f"Cryptographic QR verification failed: {exc}",
            ip_address=ip_address,
        )
        db.flush()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, forged, or expired QR code signature.",
        ) from exc

    token_uuid = str(decoded.get("tid", ""))
    qr_row = db.scalar(select(QRToken).where(QRToken.token_uuid == token_uuid))
    if qr_row is None or qr_row.signed_token != qr_token_str.strip():
        record_audit_log(
            db,
            actor=actor,
            action="QR_INVALID_SCAN",
            entity_type="qr_token",
            entity_id=token_uuid,
            reason="QR token not registered or mismatched with server token record.",
            ip_address=ip_address,
        )
        db.flush()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="QR token is unrecognized or does not match any issued order.",
        )

    if qr_row.is_revoked or not qr_row.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This QR token has been revoked or deactivated.",
        )

    if qr_row.nonce != decoded.get("jti") or qr_row.order_id != int(decoded.get("oid", -1)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QR payload metadata does not match the database token binding.",
        )

    expires_at = qr_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=utcnow().tzinfo)
    if utcnow() > expires_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QR token has expired.",
        )

    order = db.scalar(select(Order).where(Order.id == qr_row.order_id))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked order record not found.",
        )
    if order.component.component_code != decoded.get("cid") or order.approved_quantity != int(
        decoded.get("qty", -1)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="QR token payload does not match current order quantities or component.",
        )

    return qr_row, order, decoded


def verify_qr_for_user(
    db: Session,
    *,
    qr_token_str: str,
    current_user: User,
    ip_address: str | None = None,
) -> QRVerifyResponse:
    """Validate a scanned QR token and determine permissible next actions for the user."""
    try:
        _qr_row, order, _decoded = _validate_qr_against_database(
            db, qr_token_str=qr_token_str, actor=current_user, ip_address=ip_address
        )
    except HTTPException as exc:
        db.commit()
        return QRVerifyResponse(valid=False, reason=str(exc.detail), order=None)

    role = current_user.role.name
    if role == "client" and order.client_id != current_user.id:
        return QRVerifyResponse(
            valid=False,
            reason="Permission denied: this QR belongs to a different client account.",
            order=None,
        )

    can_dispatch = False
    can_confirm = (
        role == "client"
        and order.client_id == current_user.id
        and order.order_status in ("APPROVED", "DISPATCHED")
        and order.delivery_confirmation is None
    )

    return QRVerifyResponse(
        valid=True,
        reason=None,
        order=order_to_out(order),
        can_dispatch=can_dispatch,
        can_confirm_delivery=can_confirm,
    )


def dispatch_order_tx(
    db: Session,
    *,
    order_id: int,
    actor: User,
    payload: DispatchPayload,
    synced_from_offline: bool = False,
    ip_address: str | None = None,
) -> Order:
    """Execute order dispatch handover, releasing reserved stock and deducting inventory."""
    if actor.role.name not in ("worker", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workers or administrators can dispatch orders.",
        )

    if payload.device_transaction_id:
        existing_dispatch = db.scalar(
            select(DispatchRecord).where(
                DispatchRecord.device_transaction_id == payload.device_transaction_id
            )
        )
        if existing_dispatch is not None:
            existing_order = db.scalar(select(Order).where(Order.id == existing_dispatch.order_id))
            assert existing_order is not None
            return existing_order

    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update(of=Order))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found.",
        )
    if order.request.request_type == "RETURN":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Return orders must be confirmed by the client at handover.",
        )

    qr_row, qr_order, _ = _validate_qr_against_database(
        db, qr_token_str=payload.qr_token, actor=actor, ip_address=ip_address
    )
    if qr_order.id != order.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Scanned QR code belongs to a different order.",
        )

    if order.dispatch_record is not None or order.order_status != "APPROVED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Order {order.order_number} cannot be dispatched in current status "
                f"'{order.order_status}'."
            ),
        )

    dispatched_qty = payload.dispatched_quantity or order.approved_quantity
    if dispatched_qty <= 0 or dispatched_qty > order.approved_quantity:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Dispatched quantity ({dispatched_qty}) must be between 1 and "
                f"approved quantity ({order.approved_quantity})."
            ),
        )

    component = db.scalar(select(Component).where(Component.id == order.component_id))
    inventory = db.scalar(
        select(Inventory)
        .where(Inventory.component_id == order.component_id)
        .with_for_update(of=Inventory)
    )
    if component is None or inventory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory not found.")

    unissued_reserved = order.approved_quantity - dispatched_qty
    apply_stock_movement(
        db,
        component=component,
        inventory=inventory,
        actor=actor,
        transaction_type="DISPATCH_DEDUCTION",
        available_delta=unissued_reserved,
        reserved_delta=-order.approved_quantity,
        order_id=order.id,
        reference_id=order.order_number,
        reason=(
            f"Dispatched {dispatched_qty}/{order.approved_quantity} "
            f"{component.unit_of_measurement} for {order.order_number}"
            + (" (synced from offline device)" if synced_from_offline else "")
        ),
    )

    event_ts = payload.client_timestamp or utcnow()
    dispatch_status = (
        "DISPATCHED" if dispatched_qty == order.approved_quantity else "PARTIAL_DISPATCHED"
    )
    dr = DispatchRecord(
        order_id=order.id,
        qr_token_id=qr_row.id,
        worker_id=actor.id,
        dispatched_quantity=dispatched_qty,
        dispatch_status=dispatch_status,
        notes=payload.notes,
        device_id=payload.device_id,
        device_transaction_id=payload.device_transaction_id,
        synced_from_offline=synced_from_offline,
        dispatched_at=event_ts,
        recorded_at=utcnow(),
    )
    db.add(dr)

    order.dispatched_quantity = dispatched_qty
    order.order_status = "DISPATCHED"
    order.dispatch_status = dispatch_status
    order.dispatched_at = event_ts
    qr_row.dispatch_scanned_at = event_ts

    create_notification(
        db,
        user_id=order.client_id,
        notification_type="ORDER_DISPATCHED",
        title=f"Order Dispatched: {order.order_number}",
        message=(
            f"{dispatched_qty} x {component.name} dispatched by {actor.full_name}. "
            f"Scan the QR code upon handover to confirm receipt."
        ),
        related_entity_type="order",
        related_entity_id=order.id,
    )
    record_audit_log(
        db,
        actor=actor,
        action="ORDER_DISPATCH",
        entity_type="order",
        entity_id=order.id,
        reason=payload.notes or f"Dispatched quantity {dispatched_qty}",
        details={
            "order_number": order.order_number,
            "dispatched_quantity": dispatched_qty,
            "synced_from_offline": synced_from_offline,
            "device_transaction_id": payload.device_transaction_id,
        },
        ip_address=ip_address,
    )
    realtime_manager.publish_from_sync(
        event_type="ORDER_DISPATCHED",
        title="Order Dispatched",
        message=f"{order.order_number} dispatched ({dispatched_qty} x {component.component_code})",
        entity_type="order",
        entity_id=order.id,
    )
    db.flush()
    return order


def confirm_delivery_tx(
    db: Session,
    *,
    order_id: int,
    actor: User,
    payload: DeliveryConfirmPayload,
    synced_from_offline: bool = False,
    ip_address: str | None = None,
) -> Order:
    """Validate QR and record idempotent delivery receipt confirmation, marking order COMPLETED."""
    existing_confirm = db.scalar(
        select(DeliveryConfirmation).where(
            DeliveryConfirmation.device_transaction_id == payload.device_transaction_id
        )
    )
    if existing_confirm is not None:
        existing_order = db.scalar(select(Order).where(Order.id == existing_confirm.order_id))
        assert existing_order is not None
        return existing_order

    qr_row, qr_order, _ = _validate_qr_against_database(
        db, qr_token_str=payload.qr_token, actor=actor, ip_address=ip_address
    )
    if qr_order.id != order_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Scanned QR code does not belong to the requested order.",
        )

    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update(of=Order))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found.",
        )

    role = actor.role.name
    if role != "client" or order.client_id != actor.id:
        record_audit_log(
            db,
            actor=actor,
            action="PERMISSION_DENIED",
            entity_type="order",
            entity_id=order.id,
            reason="Only the client assigned to the order may confirm receipt.",
            ip_address=ip_address,
        )
        db.flush()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the client assigned to this order may confirm receipt.",
        )

    if order.delivery_confirmation is not None or order.order_status == "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Duplicate confirmation blocked: order {order.order_number} "
                "is already COMPLETED."
            ),
        )

    request_type = order.request.request_type
    if order.order_status not in ("APPROVED", "DISPATCHED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot confirm delivery while order {order.order_number} has status "
                f"'{order.order_status}'. The order must be approved and awaiting handover."
            ),
        )

    max_qty = (
        order.approved_quantity
        if order.order_status == "APPROVED"
        else order.dispatched_quantity or order.approved_quantity
    )
    confirmed_qty = payload.confirmed_quantity or max_qty
    if confirmed_qty <= 0 or confirmed_qty > max_qty:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Confirmed quantity ({confirmed_qty}) must be between 1 and {max_qty}.",
        )

    event_ts = payload.client_timestamp or utcnow()
    if order.order_status == "APPROVED":
        component = db.scalar(select(Component).where(Component.id == order.component_id))
        inventory = db.scalar(
            select(Inventory)
            .where(Inventory.component_id == order.component_id)
            .with_for_update(of=Inventory)
        )
        if component is None or inventory is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Inventory not found for this order.",
            )

        if request_type == "RETURN":
            original_order = db.scalar(
                select(Order)
                .where(Order.id == order.request.return_of_order_id)
                .with_for_update(of=Order)
            )
            if original_order is None or original_order.client_id != order.client_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The original order for this return is no longer available.",
                )
            returnable_qty = get_returnable_quantity(
                db, original_order, exclude_request_id=order.request_id
            )
            if confirmed_qty > returnable_qty:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Only {returnable_qty} units remain returnable from "
                        f"{original_order.order_number}."
                    ),
                )
            apply_stock_movement(
                db,
                component=component,
                inventory=inventory,
                actor=actor,
                transaction_type="RETURN_RECEIPT",
                available_delta=confirmed_qty,
                reserved_delta=0,
                order_id=order.id,
                reference_id=order.order_number,
                reason=(
                    f"Client returned {confirmed_qty} {component.unit_of_measurement} "
                    f"against {original_order.order_number}"
                    + (" (synced from offline device)" if synced_from_offline else "")
                ),
            )
        else:
            apply_stock_movement(
                db,
                component=component,
                inventory=inventory,
                actor=actor,
                transaction_type="DISPATCH_DEDUCTION",
                available_delta=order.approved_quantity - confirmed_qty,
                reserved_delta=-order.approved_quantity,
                order_id=order.id,
                reference_id=order.order_number,
                reason=(
                    f"Client confirmed receipt of {confirmed_qty}/{order.approved_quantity} "
                    f"{component.unit_of_measurement} for {order.order_number}"
                    + (" (synced from offline device)" if synced_from_offline else "")
                ),
            )
        db.add(
            DispatchRecord(
                order_id=order.id,
                qr_token_id=qr_row.id,
                worker_id=order.worker_id,
                dispatched_quantity=confirmed_qty,
                dispatch_status=(
                    "DISPATCHED"
                    if confirmed_qty == order.approved_quantity
                    else "PARTIAL_DISPATCHED"
                ),
                notes=payload.notes,
                device_id=payload.device_id,
                device_transaction_id=payload.device_transaction_id,
                synced_from_offline=synced_from_offline,
                dispatched_at=event_ts,
                recorded_at=utcnow(),
            )
        )
        order.dispatched_quantity = confirmed_qty
        order.dispatch_status = (
            "DISPATCHED"
            if confirmed_qty == order.approved_quantity
            else "PARTIAL_DISPATCHED"
        )
        order.dispatched_at = event_ts
        qr_row.dispatch_scanned_at = event_ts
    elif request_type == "RETURN":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Return handovers must be confirmed directly by the client scan.",
        )
    elif order.dispatch_record is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This older dispatched order has no dispatch record; "
                "ask an administrator to review it."
            ),
        )

    dc = DeliveryConfirmation(
        order_id=order.id,
        qr_token_id=qr_row.id,
        client_id=order.client_id,
        confirmed_by_user_id=actor.id,
        confirmed_quantity=confirmed_qty,
        confirmation_status="CONFIRMED",
        notes=payload.notes,
        device_id=payload.device_id,
        device_transaction_id=payload.device_transaction_id,
        synced_from_offline=synced_from_offline,
        confirmed_at=event_ts,
        recorded_at=utcnow(),
    )
    db.add(dc)

    order.order_status = "COMPLETED"
    order.confirmation_status = "CONFIRMED"
    order.completed_at = event_ts
    qr_row.delivery_scanned_at = event_ts
    qr_row.is_active = False
    qr_row.is_revoked = True
    qr_row.revoked_at = utcnow()

    event_is_return = request_type == "RETURN"
    create_notification(
        db,
        user_id=order.worker_id,
        notification_type="RETURN_COMPLETED" if event_is_return else "DELIVERY_COMPLETED",
        title=f"{'Return' if event_is_return else 'Delivery'} Completed: {order.order_number}",
        message=(
            f"{confirmed_qty} x {order.component.name} "
            f"{'return received' if event_is_return else 'delivery confirmed'} by "
            f"{actor.full_name} ({order.order_number})."
        ),
        related_entity_type="order",
        related_entity_id=order.id,
    )
    record_audit_log(
        db,
        actor=actor,
        action="RETURN_CONFIRM" if event_is_return else "DELIVERY_CONFIRM",
        entity_type="order",
        entity_id=order.id,
        reason=payload.notes
        or f"Confirmed {'return' if event_is_return else 'receipt'} quantity {confirmed_qty}",
        details={
            "order_number": order.order_number,
            "request_type": request_type,
            "confirmed_quantity": confirmed_qty,
            "device_transaction_id": payload.device_transaction_id,
            "synced_from_offline": synced_from_offline,
        },
        ip_address=ip_address,
    )
    realtime_manager.publish_from_sync(
        event_type="RETURN_CONFIRMED" if event_is_return else "DELIVERY_CONFIRMED",
        title="Return Completed" if event_is_return else "Delivery Completed",
        message=(
            f"{order.order_number} completed ({confirmed_qty} "
            f"{'returned' if event_is_return else 'received'} units)"
        ),
        entity_type="order",
        entity_id=order.id,
    )
    db.flush()
    return order


def cancel_order_tx(
    db: Session,
    *,
    order_id: int,
    actor: User,
    payload: OrderCancelPayload,
    ip_address: str | None = None,
) -> Order:
    """Cancel an approved order; completed handovers use a linked return request."""
    if actor.role.name not in ("worker", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workers or administrators can cancel orders or process returns.",
        )

    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update(of=Order))
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order {order_id} not found.",
        )
    if order.order_status == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order {order.order_number} is already CANCELLED.",
        )

    component = db.scalar(select(Component).where(Component.id == order.component_id))
    inventory = db.scalar(
        select(Inventory)
        .where(Inventory.component_id == order.component_id)
        .with_for_update(of=Inventory)
    )
    if component is None or inventory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory not found.")

    now = utcnow()
    if order.order_status == "APPROVED":
        if order.request.request_type == "ISSUE":
            apply_stock_movement(
                db,
                component=component,
                inventory=inventory,
                actor=actor,
                transaction_type="RESERVE_RELEASE",
                available_delta=order.approved_quantity,
                reserved_delta=-order.approved_quantity,
                order_id=order.id,
                reference_id=order.order_number,
                reason=f"Authorized cancellation of {order.order_number}: {payload.reason}",
            )
        order.dispatch_status = "CANCELLED"
    elif order.request.request_type == "RETURN":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Return orders must be completed by scanning the client's confirmation QR.",
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Only an approved order can be cancelled here. To return delivered stock, "
                "the client must submit a linked return request and confirm it by QR scan."
            ),
        )

    order.order_status = "CANCELLED"
    order.cancelled_at = now
    order.request.status = "CANCELLED"

    for qr in order.qr_tokens:
        qr.is_active = False
        qr.is_revoked = True
        qr.revoked_at = now

    create_notification(
        db,
        user_id=order.client_id,
        notification_type="ORDER_CANCELLED",
        title=f"Order Cancelled: {order.order_number}",
        message=f"Order {order.order_number} cancelled/returned: {payload.reason}",
        related_entity_type="order",
        related_entity_id=order.id,
    )
    record_audit_log(
        db,
        actor=actor,
        action="ORDER_CANCEL",
        entity_type="order",
        entity_id=order.id,
        reason=payload.reason,
        details={"order_number": order.order_number},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(order)
    return order


def process_offline_sync_batch(
    db: Session,
    *,
    batch: OfflineSyncBatchRequest,
    actor: User,
    ip_address: str | None = None,
) -> OfflineSyncBatchResponse:
    """Idempotently synchronize queued offline dispatch and delivery confirmation events."""
    ordered_events = sorted(
        batch.events,
        key=lambda ev: (0 if ev.event_type == "DISPATCH" else 1, ev.client_timestamp),
    )

    results: list[OfflineSyncEventResult] = []
    applied_count = 0
    duplicate_count = 0
    conflict_count = 0
    rejected_count = 0

    for ev in ordered_events:
        res = _process_single_sync_event(db, ev=ev, actor=actor, ip_address=ip_address)
        results.append(res)
        if res.sync_status == "APPLIED":
            applied_count += 1
        elif res.sync_status == "DUPLICATE_IGNORED":
            duplicate_count += 1
        elif res.sync_status == "CONFLICT":
            conflict_count += 1
        else:
            rejected_count += 1

    db.commit()
    return OfflineSyncBatchResponse(
        results=results,
        applied_count=applied_count,
        duplicate_count=duplicate_count,
        conflict_count=conflict_count,
        rejected_count=rejected_count,
    )


def _process_single_sync_event(
    db: Session,
    *,
    ev: OfflineSyncEventInput,
    actor: User,
    ip_address: str | None,
) -> OfflineSyncEventResult:
    existing_log = db.scalar(
        select(OfflineSyncLog).where(
            OfflineSyncLog.client_transaction_uuid == ev.client_transaction_uuid
        )
    )
    if existing_log is not None:
        return OfflineSyncEventResult(
            client_transaction_uuid=ev.client_transaction_uuid,
            sync_status="DUPLICATE_IGNORED",
            order_id=existing_log.order_id,
            message="Transaction UUID already processed; duplicate retry safely ignored.",
        )

    raw_payload = json.dumps(ev.model_dump(mode="json"), default=str)
    qr_token_uuid: str | None = None
    target_order_id: int | None = None

    try:
        with db.begin_nested():
            qr_row, order, _ = _validate_qr_against_database(
                db, qr_token_str=ev.qr_token, actor=actor, ip_address=ip_address
            )
            qr_token_uuid = qr_row.token_uuid
            target_order_id = order.id

            if ev.event_type == "DISPATCH":
                if actor.role.name != "admin":
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=(
                            "Worker-side offline dispatch is disabled; "
                            "the client confirms handover."
                        ),
                    )
                updated_order = dispatch_order_tx(
                    db,
                    order_id=order.id,
                    actor=actor,
                    payload=DispatchPayload(
                        dispatched_quantity=ev.quantity,
                        qr_token=ev.qr_token,
                        notes=ev.notes,
                        device_id=ev.device_id,
                        device_transaction_id=ev.client_transaction_uuid,
                        client_timestamp=ev.client_timestamp,
                    ),
                    synced_from_offline=True,
                    ip_address=ip_address,
                )
            else:
                updated_order = confirm_delivery_tx(
                    db,
                    order_id=order.id,
                    actor=actor,
                    payload=DeliveryConfirmPayload(
                        qr_token=ev.qr_token,
                        confirmed_quantity=ev.quantity,
                        notes=ev.notes,
                        device_id=ev.device_id,
                        device_transaction_id=ev.client_transaction_uuid,
                        client_timestamp=ev.client_timestamp,
                    ),
                    synced_from_offline=True,
                    ip_address=ip_address,
                )

            db.add(
                OfflineSyncLog(
                    client_transaction_uuid=ev.client_transaction_uuid,
                    user_id=actor.id,
                    device_id=ev.device_id,
                    event_type=ev.event_type,
                    order_id=updated_order.id,
                    qr_token_uuid=qr_token_uuid,
                    payload_json=raw_payload,
                    sync_status="APPLIED",
                    error_message=None,
                    client_timestamp=ev.client_timestamp,
                )
            )
            db.flush()
            return OfflineSyncEventResult(
                client_transaction_uuid=ev.client_transaction_uuid,
                sync_status="APPLIED",
                order_id=updated_order.id,
                order_number=updated_order.order_number,
                order_status=updated_order.order_status,
                message=f"Offline {ev.event_type} synchronized for {updated_order.order_number}.",
            )
    except IntegrityError:
        return OfflineSyncEventResult(
            client_transaction_uuid=ev.client_transaction_uuid,
            sync_status="DUPLICATE_IGNORED",
            order_id=target_order_id,
            message="Concurrent duplicate transaction UUID safely ignored.",
        )
    except HTTPException as exc:
        sync_status: Literal["CONFLICT", "REJECTED"] = (
            "CONFLICT"
            if exc.status_code == status.HTTP_409_CONFLICT
            else "REJECTED"
        )
        try:
            with db.begin_nested():
                db.add(
                    OfflineSyncLog(
                        client_transaction_uuid=ev.client_transaction_uuid,
                        user_id=actor.id,
                        device_id=ev.device_id,
                        event_type=ev.event_type,
                        order_id=target_order_id,
                        qr_token_uuid=qr_token_uuid,
                        payload_json=raw_payload,
                        sync_status=sync_status,
                        error_message=str(exc.detail),
                        client_timestamp=ev.client_timestamp,
                    )
                )
                db.flush()
        except IntegrityError:
            return OfflineSyncEventResult(
                client_transaction_uuid=ev.client_transaction_uuid,
                sync_status="DUPLICATE_IGNORED",
                order_id=target_order_id,
                message="Transaction UUID already logged.",
            )
        return OfflineSyncEventResult(
            client_transaction_uuid=ev.client_transaction_uuid,
            sync_status=sync_status,
            order_id=target_order_id,
            message=str(exc.detail),
        )
