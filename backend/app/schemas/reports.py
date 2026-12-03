"""Analytics dashboard, audit logs, and notification schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    """Audit trail record for administrative oversight."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: int | None = None
    actor_email: str | None = None
    actor_role: str | None = None
    action: str
    entity_type: str
    entity_id: str | None = None
    reason: str | None = None
    details_json: str | None = None
    ip_address: str | None = None
    created_at: datetime


class NotificationOut(BaseModel):
    """Real-time and persistent user/role notification."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None = None
    target_role: str | None = None
    notification_type: str
    title: str
    message: str
    related_entity_type: str | None = None
    related_entity_id: int | None = None
    is_read: bool
    created_at: datetime
    read_at: datetime | None = None


class LowStockItemOut(BaseModel):
    """Low stock alert summary entry."""

    component_id: int
    component_code: str
    name: str
    category: str
    available_stock: int
    reserved_stock: int
    minimum_stock_threshold: int
    storage_location: str | None = None


class CategoryBreakdownOut(BaseModel):
    """Stock counts grouped by component category."""

    category: str
    component_count: int
    total_units: int
    available_units: int


class DashboardAnalyticsOut(BaseModel):
    """High-level KPI metrics and alerts for dashboards."""

    total_components: int
    total_stock_units: int
    available_stock_units: int
    reserved_stock_units: int
    low_stock_count: int
    pending_requests_count: int
    approved_orders_count: int
    dispatched_orders_count: int
    completed_deliveries_count: int
    rejected_requests_count: int
    cancelled_orders_count: int
    low_stock_items: list[LowStockItemOut]
    category_breakdown: list[CategoryBreakdownOut]
