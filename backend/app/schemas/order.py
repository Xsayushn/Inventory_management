"""Request, order, QR verification, dispatch, delivery, and offline sync schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ComponentRequestCreate(BaseModel):
    """Client request creation payload."""

    component_id: int = Field(gt=0)
    request_type: Literal["ISSUE", "RETURN"] = "ISSUE"
    return_of_order_id: int | None = Field(default=None, gt=0)
    requested_quantity: int = Field(gt=0, le=1_000_000)
    purpose: str = Field(min_length=3, max_length=255)
    project_name: str | None = Field(default=None, max_length=160)
    remarks: str | None = Field(default=None, max_length=1000)


class ApproveRequestPayload(BaseModel):
    """Worker approval payload allowing optional partial approval <= requested quantity."""

    approved_quantity: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)


class RejectRequestPayload(BaseModel):
    """Worker rejection payload requiring a reason."""

    rejection_reason: str = Field(min_length=3, max_length=500)


class DispatchPayload(BaseModel):
    """Admin-only legacy dispatch payload for reconciliation of older orders."""

    dispatched_quantity: int | None = Field(default=None, gt=0)
    qr_token: str = Field(min_length=10)
    notes: str | None = Field(default=None, max_length=500)
    device_id: str | None = Field(default=None, max_length=120)
    device_transaction_id: str | None = Field(default=None, max_length=64)
    client_timestamp: datetime | None = None


class DeliveryConfirmPayload(BaseModel):
    """Client delivery receipt confirmation payload with idempotent transaction UUID."""

    qr_token: str = Field(min_length=10)
    confirmed_quantity: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)
    device_id: str | None = Field(default=None, max_length=120)
    device_transaction_id: str = Field(min_length=8, max_length=64)
    client_timestamp: datetime | None = None


class OrderCancelPayload(BaseModel):
    """Authorized cancellation/return restoring reserved or dispatched inventory."""

    reason: str = Field(min_length=3, max_length=500)


class QRTokenOut(BaseModel):
    """Signed QR token metadata attached to an approved order."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    token_uuid: str
    order_id: int
    signed_token: str
    issued_at: datetime
    expires_at: datetime
    is_active: bool
    is_revoked: bool
    dispatch_scanned_at: datetime | None = None
    delivery_scanned_at: datetime | None = None


class DispatchRecordOut(BaseModel):
    """Dispatch handover confirmation record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    worker_id: int
    worker_name: str
    dispatched_quantity: int
    dispatch_status: str
    notes: str | None = None
    device_id: str | None = None
    device_transaction_id: str | None = None
    synced_from_offline: bool
    dispatched_at: datetime
    recorded_at: datetime


class DeliveryConfirmationOut(BaseModel):
    """Client receipt confirmation record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    client_id: int
    client_name: str
    confirmed_by_user_id: int
    confirmed_by_name: str
    confirmed_quantity: int
    confirmation_status: str
    notes: str | None = None
    device_id: str | None = None
    device_transaction_id: str
    synced_from_offline: bool
    confirmed_at: datetime
    recorded_at: datetime


class OrderOut(BaseModel):
    """Full order lifecycle representation with separated status fields."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_number: str
    request_id: int
    request_number: str
    request_type: Literal["ISSUE", "RETURN"]
    return_of_order_id: int | None = None
    return_of_order_number: str | None = None
    client_id: int
    client_name: str
    worker_id: int
    worker_name: str
    component_id: int
    component_code: str
    component_name: str
    unit_of_measurement: str
    storage_location: str | None = None
    requested_quantity: int
    approved_quantity: int
    dispatched_quantity: int | None = None
    order_status: str
    dispatch_status: str
    confirmation_status: str
    purpose: str
    project_name: str | None = None
    created_at: datetime
    approved_at: datetime
    dispatched_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    active_qr_token: QRTokenOut | None = None
    dispatch_record: DispatchRecordOut | None = None
    delivery_confirmation: DeliveryConfirmationOut | None = None


class ComponentRequestOut(BaseModel):
    """Request item joined with component metadata and optional linked order summary."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    request_number: str
    client_id: int
    client_name: str
    client_department: str | None = None
    component_id: int
    request_type: Literal["ISSUE", "RETURN"]
    return_of_order_id: int | None = None
    return_of_order_number: str | None = None
    component_code: str
    component_name: str
    unit_of_measurement: str
    available_stock: int
    requested_quantity: int
    approved_quantity: int | None = None
    purpose: str
    project_name: str | None = None
    remarks: str | None = None
    status: str
    reviewed_by: int | None = None
    reviewer_name: str | None = None
    reviewed_at: datetime | None = None
    rejection_reason: str | None = None
    created_at: datetime
    order_id: int | None = None
    order_number: str | None = None
    order_status: str | None = None
    dispatch_status: str | None = None
    confirmation_status: str | None = None


class QRVerifyRequest(BaseModel):
    """Verify a scanned QR token against backend cryptographic signature & order state."""

    qr_token: str = Field(min_length=10)


class QRVerifyResponse(BaseModel):
    """Validation result returned for scanned QR tokens."""

    valid: bool
    reason: str | None = None
    order: OrderOut | None = None
    can_dispatch: bool = False
    can_confirm_delivery: bool = False


class OfflineSyncEventInput(BaseModel):
    """Single queued offline dispatch or delivery confirmation event."""

    client_transaction_uuid: str = Field(min_length=8, max_length=64)
    event_type: Literal["DISPATCH", "DELIVERY_CONFIRM"]
    qr_token: str = Field(min_length=10)
    quantity: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)
    device_id: str | None = Field(default=None, max_length=120)
    client_timestamp: datetime


class OfflineSyncBatchRequest(BaseModel):
    """Batch upload of locally queued IndexedDB events upon reconnection."""

    events: list[OfflineSyncEventInput] = Field(min_length=1, max_length=200)


class OfflineSyncEventResult(BaseModel):
    """Per-event outcome preserving strict idempotency on retry."""

    client_transaction_uuid: str
    sync_status: Literal["APPLIED", "DUPLICATE_IGNORED", "CONFLICT", "REJECTED"]
    order_id: int | None = None
    order_number: str | None = None
    order_status: str | None = None
    message: str


class OfflineSyncBatchResponse(BaseModel):
    """Aggregated synchronization batch response."""

    results: list[OfflineSyncEventResult]
    applied_count: int
    duplicate_count: int
    conflict_count: int
    rejected_count: int


class OfflineSyncLogOut(BaseModel):
    """Admin/user-visible persisted offline sync log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    client_transaction_uuid: str
    user_id: int
    user_name: str
    device_id: str | None = None
    event_type: str
    order_id: int | None = None
    qr_token_uuid: str | None = None
    sync_status: str
    error_message: str | None = None
    client_timestamp: datetime
    synced_at: datetime
