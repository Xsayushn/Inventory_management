"""Component catalogue, stock adjustments, ledger, and Excel import schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ExcelImportMode = Literal["insert_new_only", "update_stock_only", "upsert_merge"]


class ComponentBase(BaseModel):
    """Shared fields describing an inventory component."""

    component_code: str = Field(min_length=2, max_length=64)
    part_number: str | None = Field(default=None, max_length=120)
    sap_part_code: str | None = Field(default=None, max_length=64)
    new_part_code: str | None = Field(default=None, max_length=160)
    name: str = Field(min_length=2, max_length=255)
    category: str = Field(default="General", min_length=1, max_length=120)
    machine_line: str | None = Field(default=None, max_length=160)
    description: str | None = None
    unit_of_measurement: str = Field(default="PCS", min_length=1, max_length=32)
    storage_location: str | None = Field(default=None, max_length=160)
    supplier_details: str | None = None
    minimum_stock_threshold: int = Field(default=5, ge=0)


class ComponentCreateRequest(ComponentBase):
    """Create a new component with optional opening stock."""

    initial_stock: int = Field(default=0, ge=0)
    reason: str = Field(default="Initial component registration", min_length=3, max_length=500)


class ComponentUpdateRequest(BaseModel):
    """Partial or full update to component metadata and threshold."""

    part_number: str | None = Field(default=None, max_length=120)
    sap_part_code: str | None = Field(default=None, max_length=64)
    new_part_code: str | None = Field(default=None, max_length=160)
    name: str | None = Field(default=None, min_length=2, max_length=255)
    category: str | None = Field(default=None, min_length=1, max_length=120)
    machine_line: str | None = Field(default=None, max_length=160)
    description: str | None = None
    unit_of_measurement: str | None = Field(default=None, min_length=1, max_length=32)
    storage_location: str | None = Field(default=None, max_length=160)
    supplier_details: str | None = None
    minimum_stock_threshold: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class ComponentOut(ComponentBase):
    """Component catalog item joined with real-time inventory balances."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    is_active: bool
    total_stock: int
    available_stock: int
    reserved_stock: int
    is_low_stock: bool
    last_updated_at: datetime
    created_at: datetime
    updated_at: datetime


class ManualStockAdjustRequest(BaseModel):
    """Admin-only manual stock adjustment requiring an explicit reason for audit logs."""

    delta: int = Field(..., description="Positive to add stock, negative to deduct stock")
    reason: str = Field(min_length=4, max_length=500)

    @field_validator("delta")
    @classmethod
    def delta_nonzero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("Adjustment delta must be non-zero.")
        return v


class InventoryTransactionOut(BaseModel):
    """Immutable inventory ledger record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    component_id: int
    component_code: str
    component_name: str
    order_id: int | None = None
    order_number: str | None = None
    performed_by: int
    performed_by_name: str
    transaction_type: str
    quantity_delta: int
    available_delta: int
    reserved_delta: int
    total_before: int
    total_after: int
    available_before: int
    available_after: int
    reserved_before: int
    reserved_after: int
    reason: str
    reference_id: str | None = None
    created_at: datetime


class ExcelImportRowPreview(BaseModel):
    """Validated preview entry for a single row from an uploaded Excel workbook."""

    row_number: int
    sheet_name: str
    component_code: str
    name: str
    category: str = "General"
    machine_line: str | None = None
    part_number: str | None = None
    sap_part_code: str | None = None
    new_part_code: str | None = None
    unit_of_measurement: str = "PCS"
    storage_location: str | None = None
    supplier_details: str | None = None
    description: str | None = None
    incoming_stock: int | None = None
    minimum_stock_threshold: int | None = None
    existing_stock: int | None = None
    action: Literal["INSERT", "UPDATE", "SKIP_EXISTS", "SKIP_NOT_FOUND", "DUPLICATE", "INVALID"]
    errors: list[str] = Field(default_factory=list)


class ExcelImportPreviewResponse(BaseModel):
    """Full validation preview before administrator confirms Excel changes."""

    filename: str
    import_mode: ExcelImportMode
    detected_format: str
    total_rows_scanned: int
    valid_insert_count: int
    valid_update_count: int
    duplicate_count: int
    invalid_count: int
    skipped_count: int
    rows: list[ExcelImportRowPreview]


class ExcelImportConfirmRequest(BaseModel):
    """Confirmed import payload containing validated rows to apply transactionally."""

    filename: str
    import_mode: ExcelImportMode
    reason: str = Field(default="Excel inventory import", min_length=3, max_length=500)
    notify_clients: bool = True
    rows: list[ExcelImportRowPreview]


class ExcelImportConfirmResponse(BaseModel):
    """Summary returned after atomic Excel import commit."""

    inserted_count: int
    updated_count: int
    skipped_count: int
    errors: list[str] = Field(default_factory=list)
