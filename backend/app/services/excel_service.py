"""Excel workbook import preview/commit and inventory/transaction export using Pandas & OpenPyXL."""

from __future__ import annotations

import hashlib
import io
import re
from typing import Any, Literal

import openpyxl
import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, noload

from app.core.security import utcnow
from app.models import Component, Inventory, InventoryTransaction, Notification, User
from app.schemas.inventory import (
    ExcelImportConfirmRequest,
    ExcelImportConfirmResponse,
    ExcelImportMode,
    ExcelImportPreviewResponse,
    ExcelImportRowPreview,
)
from app.services.audit_service import record_audit_log
from app.services.realtime import realtime_manager

EXCEL_FORMULA_ERRORS = {"#VALUE!", "#REF!", "#NAME?", "#N/A", "#DIV/0!", "#NUM!", "#NULL!"}

STANDARD_COLUMN_ALIASES: dict[str, set[str]] = {
    "component_code": {"component_code", "component id", "component_id", "code", "sku", "id"},
    "name": {"name", "component_name", "component name", "description", "item name", "part name"},
    "category": {"category", "group", "type"},
    "machine_line": {"machine_line", "machine", "machine name", "machine number", "line"},
    "part_number": {"part_number", "part no", "part no:", "part_no"},
    "sap_part_code": {"sap_part_code", "sap part code", "sap code", "sap_code"},
    "new_part_code": {"new_part_code", "new part code"},
    "unit_of_measurement": {"unit_of_measurement", "uom", "unit"},
    "total_stock": {"total_stock", "stock", "quantity", "qty", "closing stock", "available_stock"},
    "minimum_stock_threshold": {
        "minimum_stock_threshold",
        "min_stock",
        "min stock",
        "min. stock level",
        "min threshold",
        "threshold",
    },
    "storage_location": {"storage_location", "location", "bin", "rack"},
    "supplier_details": {
        "supplier_details",
        "supplier",
        "tool suppliers & contact detail",
        "vendor",
    },
    "description": {"notes", "details", "remarks"},
}


def _clean_text(val: Any) -> str | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    text = str(val).strip()
    if not text or text.lower() == "nan":
        return None
    # Strip trailing ".0" produced by Excel numeric cells for IDs/SAP codes
    if re.fullmatch(r"\d+\.0", text):
        return text[:-2]
    return text


def _parse_int_field(
    val: Any,
    *,
    field_label: str,
    allow_empty_as: int | None = None,
) -> tuple[int | None, str | None]:
    cleaned = _clean_text(val)
    if cleaned is None:
        return allow_empty_as, None
    if cleaned.upper() in EXCEL_FORMULA_ERRORS:
        return None, f"{field_label} contains Excel formula error ({cleaned})."
    try:
        num = float(cleaned.replace(",", ""))
    except ValueError:
        return None, f"{field_label} value '{cleaned}' is not a valid integer."
    if not num.is_integer():
        return None, f"{field_label} value '{cleaned}' must be a whole number."
    int_val = int(num)
    if int_val < 0:
        return None, f"{field_label} value ({int_val}) cannot be negative."
    return int_val, None


def _derive_indus_component_code(
    *,
    sap_code: str | None,
    new_code: str | None,
    part_no: str | None,
    name: str,
    sheet_name: str,
) -> str:
    if sap_code:
        token = re.sub(r"[^A-Za-z0-9_-]", "", sap_code.split(",")[0].strip())
        if token:
            return f"IND-{token}"[:64]
    if new_code:
        token = re.sub(r"[^A-Za-z0-9_-]", "", new_code.split(",")[0].strip())
        if token:
            return f"IND-{token}"[:64]
    if part_no:
        token = re.sub(r"[^A-Za-z0-9_-]", "", part_no.strip())
        if token:
            return f"IND-{token[:48]}"
    digest = hashlib.sha1(f"{sheet_name}:{name}".encode()).hexdigest()[:10].upper()
    return f"IND-{digest}"


def _detect_and_parse_rows(
    file_bytes: bytes,
    *,
    max_sheets: int = 300,
) -> tuple[str, list[dict[str, Any]]]:
    """Parse either Standard Flat Excel tables or Indus Tool Room multi-sheet workbooks."""
    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unable to read Excel file: {exc}",
        ) from exc

    parsed_rows: list[dict[str, Any]] = []
    detected_format = "standard_table"

    for idx, sheet_name in enumerate(wb.sheetnames):
        if idx >= max_sheets:
            break
        ws = wb[sheet_name]
        rows_iter = list(ws.iter_rows(values_only=True))
        if not rows_iter:
            continue

        # Check for Indus tool room sheet header ("Closing Stock" / "Stock with Tool Room")
        indus_header_idx: int | None = None
        machine_label: str | None = None
        for r_idx, row in enumerate(rows_iter[:15]):
            joined = " | ".join(_clean_text(c) or "" for c in row[:6])
            if "Machine Name:" in joined:
                machine_label = joined.split("Machine Name:", 1)[1].strip(" |")
            elif "Machine Number:" in joined and not machine_label:
                machine_label = joined.split("Machine Number:", 1)[1].strip(" |")
            row_lower = {(_clean_text(c) or "").lower() for c in row[:15]}
            if "description" in row_lower and (
                "sap part code" in row_lower or "stock with tool room" in row_lower
            ):
                indus_header_idx = r_idx
                break

        if indus_header_idx is not None:
            detected_format = "indus_toolroom_ledger"
            col_header_row = rows_iter[indus_header_idx]
            sub_header_row = (
                rows_iter[indus_header_idx + 1] if indus_header_idx + 1 < len(rows_iter) else ()
            )
            col_map: dict[str, int] = {}
            for c_idx, cell in enumerate(col_header_row[:16]):
                c_txt = (_clean_text(cell) or "").lower()
                sub_txt = (
                    (_clean_text(sub_header_row[c_idx]) or "").lower()
                    if c_idx < len(sub_header_row)
                    else ""
                )
                if c_txt in ("description", "part name"):
                    col_map["name"] = c_idx
                elif c_txt.startswith("part no"):
                    col_map["part_number"] = c_idx
                elif "sap part code" in c_txt:
                    col_map["sap_part_code"] = c_idx
                elif "new part code" in c_txt:
                    col_map["new_part_code"] = c_idx
                elif "min. stock" in c_txt or "min stock" in c_txt:
                    col_map["minimum_stock_threshold"] = c_idx
                elif "tool suppliers" in c_txt:
                    col_map["supplier_details"] = c_idx
                elif c_txt == "location":
                    col_map["storage_location"] = c_idx
                if "closing stock" in sub_txt:
                    col_map["total_stock"] = c_idx

            if "name" not in col_map or "total_stock" not in col_map:
                continue

            data_start = indus_header_idx + 2
            for r_offset, row in enumerate(rows_iter[data_start:], start=data_start + 1):
                name_val = _clean_text(row[col_map["name"]] if col_map["name"] < len(row) else None)
                if not name_val:
                    continue
                if name_val.lower().startswith(("total", "prepared by", "checked by")):
                    continue

                part_no = (
                    _clean_text(row[col_map["part_number"]])
                    if "part_number" in col_map and col_map["part_number"] < len(row)
                    else None
                )
                sap_code = (
                    _clean_text(row[col_map["sap_part_code"]])
                    if "sap_part_code" in col_map and col_map["sap_part_code"] < len(row)
                    else None
                )
                new_code = (
                    _clean_text(row[col_map["new_part_code"]])
                    if "new_part_code" in col_map and col_map["new_part_code"] < len(row)
                    else None
                )
                stock_raw = (
                    row[col_map["total_stock"]] if col_map["total_stock"] < len(row) else None
                )
                min_raw = (
                    row[col_map["minimum_stock_threshold"]]
                    if "minimum_stock_threshold" in col_map
                    and col_map["minimum_stock_threshold"] < len(row)
                    else None
                )
                location = (
                    _clean_text(row[col_map["storage_location"]])
                    if "storage_location" in col_map and col_map["storage_location"] < len(row)
                    else None
                )
                supplier = (
                    _clean_text(row[col_map["supplier_details"]])
                    if "supplier_details" in col_map and col_map["supplier_details"] < len(row)
                    else None
                )

                code = _derive_indus_component_code(
                    sap_code=sap_code,
                    new_code=new_code,
                    part_no=part_no,
                    name=name_val,
                    sheet_name=sheet_name,
                )
                parsed_rows.append(
                    {
                        "row_number": r_offset,
                        "sheet_name": sheet_name.strip(),
                        "component_code": code,
                        "name": name_val[:255],
                        "category": sheet_name.strip()[:120] or "Spare Parts",
                        "machine_line": (machine_label or sheet_name.strip())[:160],
                        "part_number": part_no[:120] if part_no else None,
                        "sap_part_code": sap_code[:64] if sap_code else None,
                        "new_part_code": new_code[:160] if new_code else None,
                        "unit_of_measurement": "PCS",
                        "storage_location": location[:160] if location else None,
                        "supplier_details": supplier,
                        "description": None,
                        "raw_stock": stock_raw,
                        "raw_min_stock": min_raw,
                    }
                )
            continue

        # Standard Flat Table parsing using Pandas built from raw OpenPyXL rows
        # so formula error strings like #VALUE! / #N/A stay intact for validation.
        if len(rows_iter) < 2:
            continue
        header_row = [str(col).strip() if col is not None else "" for col in rows_iter[0]]
        data_rows = rows_iter[1:]
        width = max(len(header_row), max((len(row) for row in data_rows), default=0))
        header_row.extend(f"__extra_column_{idx}" for idx in range(len(header_row), width))

        normalized_cols: dict[str, str] = {}
        for col in header_row:
            col_key = str(col).strip().lower()
            for target_field, aliases in STANDARD_COLUMN_ALIASES.items():
                if col_key in aliases and target_field not in normalized_cols:
                    normalized_cols[target_field] = str(col)
                    break

        if "component_code" not in normalized_cols and "name" not in normalized_cols:
            continue

        padded_rows = [row + (None,) * (width - len(row)) for row in data_rows]
        df = pd.DataFrame(padded_rows, columns=header_row)

        for row_idx, row_series in df.iterrows():
            raw_code = (
                _clean_text(row_series[normalized_cols["component_code"]])
                if "component_code" in normalized_cols
                else None
            )
            raw_name = (
                _clean_text(row_series[normalized_cols["name"]])
                if "name" in normalized_cols
                else None
            )
            if raw_code is None and raw_name is None:
                continue

            parsed_rows.append(
                {
                    "row_number": int(row_idx) + 2,
                    "sheet_name": sheet_name,
                    "component_code": (raw_code or "")[:64],
                    "name": (raw_name or "")[:255],
                    "category": (
                        _clean_text(row_series[normalized_cols["category"]])
                        if "category" in normalized_cols
                        else None
                    )
                    or "General",
                    "machine_line": (
                        _clean_text(row_series[normalized_cols["machine_line"]])
                        if "machine_line" in normalized_cols
                        else None
                    ),
                    "part_number": (
                        _clean_text(row_series[normalized_cols["part_number"]])
                        if "part_number" in normalized_cols
                        else None
                    ),
                    "sap_part_code": (
                        _clean_text(row_series[normalized_cols["sap_part_code"]])
                        if "sap_part_code" in normalized_cols
                        else None
                    ),
                    "new_part_code": (
                        _clean_text(row_series[normalized_cols["new_part_code"]])
                        if "new_part_code" in normalized_cols
                        else None
                    ),
                    "unit_of_measurement": (
                        _clean_text(row_series[normalized_cols["unit_of_measurement"]])
                        if "unit_of_measurement" in normalized_cols
                        else None
                    )
                    or "PCS",
                    "storage_location": (
                        _clean_text(row_series[normalized_cols["storage_location"]])
                        if "storage_location" in normalized_cols
                        else None
                    ),
                    "supplier_details": (
                        _clean_text(row_series[normalized_cols["supplier_details"]])
                        if "supplier_details" in normalized_cols
                        else None
                    ),
                    "description": (
                        _clean_text(row_series[normalized_cols["description"]])
                        if "description" in normalized_cols
                        else None
                    ),
                    "raw_stock": (
                        row_series[normalized_cols["total_stock"]]
                        if "total_stock" in normalized_cols
                        else None
                    ),
                    "raw_min_stock": (
                        row_series[normalized_cols["minimum_stock_threshold"]]
                        if "minimum_stock_threshold" in normalized_cols
                        else None
                    ),
                }
            )

    wb.close()
    return detected_format, parsed_rows


def preview_excel_import(
    db: Session,
    *,
    filename: str,
    file_bytes: bytes,
    import_mode: ExcelImportMode,
) -> ExcelImportPreviewResponse:
    """Validate an uploaded Excel workbook and return an actionable diff preview."""
    detected_format, raw_rows = _detect_and_parse_rows(file_bytes)
    if not raw_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "No recognizable component columns found in the Excel file. "
                "Include columns such as component_code, name, total_stock, "
                "and minimum_stock_threshold."
            ),
        )

    existing_components = {
        comp.component_code: comp for comp in db.scalars(select(Component)).all()
    }
    seen_codes: set[str] = set()

    preview_rows: list[ExcelImportRowPreview] = []
    valid_insert_count = 0
    valid_update_count = 0
    duplicate_count = 0
    invalid_count = 0
    skipped_count = 0

    for item in raw_rows:
        errors: list[str] = []
        code = str(item["component_code"]).strip()
        name = str(item["name"]).strip()

        if not code:
            errors.append("Missing component_code.")
        if not name:
            errors.append("Missing component name.")

        stock_val, stock_err = _parse_int_field(
            item["raw_stock"], field_label="Stock", allow_empty_as=0
        )
        if stock_err:
            errors.append(stock_err)

        min_val, min_err = _parse_int_field(
            item["raw_min_stock"], field_label="Minimum threshold", allow_empty_as=5
        )
        if min_err:
            raw_min_txt = _clean_text(item["raw_min_stock"])
            is_indus_text_min = (
                detected_format == "indus_toolroom_ledger"
                and raw_min_txt is not None
                and not raw_min_txt.lstrip("-").isdigit()
            )
            if is_indus_text_min:
                min_val = 5
            else:
                errors.append(min_err)

        is_duplicate = False
        if code:
            if code in seen_codes:
                is_duplicate = True
                errors.append(f"Duplicate component_code '{code}' within uploaded workbook.")
            else:
                seen_codes.add(code)

        existing = existing_components.get(code) if code else None
        existing_stock = (
            existing.inventory.available_stock if existing and existing.inventory else None
        )

        action: Literal["INSERT", "UPDATE", "SKIP_EXISTS", "SKIP_NOT_FOUND", "DUPLICATE", "INVALID"]
        if is_duplicate:
            action = "DUPLICATE"
            duplicate_count += 1
        elif errors:
            action = "INVALID"
            invalid_count += 1
        elif existing is not None:
            if import_mode == "insert_new_only":
                action = "SKIP_EXISTS"
                skipped_count += 1
            else:
                if (
                    existing.inventory
                    and stock_val is not None
                    and stock_val < existing.inventory.reserved_stock
                ):
                    action = "INVALID"
                    errors.append(
                        f"Incoming total stock ({stock_val}) cannot be less than "
                        f"currently reserved stock ({existing.inventory.reserved_stock})."
                    )
                    invalid_count += 1
                else:
                    action = "UPDATE"
                    valid_update_count += 1
        else:
            if import_mode == "update_stock_only":
                action = "SKIP_NOT_FOUND"
                skipped_count += 1
            else:
                action = "INSERT"
                valid_insert_count += 1

        preview_rows.append(
            ExcelImportRowPreview(
                row_number=int(item["row_number"]),
                sheet_name=str(item["sheet_name"]),
                component_code=code,
                name=name,
                category=str(item["category"]),
                machine_line=item["machine_line"],
                part_number=item["part_number"],
                sap_part_code=item["sap_part_code"],
                new_part_code=item["new_part_code"],
                unit_of_measurement=str(item["unit_of_measurement"]),
                storage_location=item["storage_location"],
                supplier_details=item["supplier_details"],
                description=item["description"],
                incoming_stock=stock_val,
                minimum_stock_threshold=min_val,
                existing_stock=existing_stock,
                action=action,
                errors=errors,
            )
        )

    return ExcelImportPreviewResponse(
        filename=filename,
        import_mode=import_mode,
        detected_format=detected_format,
        total_rows_scanned=len(preview_rows),
        valid_insert_count=valid_insert_count,
        valid_update_count=valid_update_count,
        duplicate_count=duplicate_count,
        invalid_count=invalid_count,
        skipped_count=skipped_count,
        rows=preview_rows,
    )


def _record_import_stock_movement(
    db: Session,
    *,
    component: Component,
    inventory: Inventory,
    actor: User,
    transaction_type: str,
    available_delta: int,
    reason: str,
    reference_id: str,
) -> None:
    """Update balances and stage one ledger entry without broadcasting per row."""
    total_before = inventory.total_stock
    available_before = inventory.available_stock
    reserved_before = inventory.reserved_stock
    available_after = available_before + available_delta
    reserved_after = reserved_before
    total_after = available_after + reserved_after

    if available_after < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient available stock for {component.component_code} ({component.name}): "
                f"available={available_before}, requested change={available_delta}."
            ),
        )

    inventory.available_stock = available_after
    inventory.reserved_stock = reserved_after
    inventory.total_stock = total_after
    inventory.version += 1
    inventory.last_updated_at = utcnow()
    db.add(
        InventoryTransaction(
            component=component,
            order_id=None,
            performed_by=actor.id,
            transaction_type=transaction_type,
            quantity_delta=total_after - total_before,
            available_delta=available_delta,
            reserved_delta=0,
            total_before=total_before,
            total_after=total_after,
            available_before=available_before,
            available_after=available_after,
            reserved_before=reserved_before,
            reserved_after=reserved_after,
            reason=reason,
            reference_id=reference_id,
        )
    )


def _upsert_import_low_stock_alerts(
    db: Session,
    touched_components: list[tuple[Component, Inventory]],
) -> None:
    """Upsert low-stock alerts in batches instead of querying twice per row."""
    low_stock = [
        (component, inventory)
        for component, inventory in touched_components
        if inventory.available_stock <= component.minimum_stock_threshold
    ]
    if not low_stock:
        return

    low_stock_by_id = {component.id: (component, inventory) for component, inventory in low_stock}
    existing_by_key: dict[tuple[int, str], Notification] = {}
    component_ids = list(low_stock_by_id)
    for offset in range(0, len(component_ids), 500):
        id_batch = component_ids[offset : offset + 500]
        notifications = db.scalars(
            select(Notification).where(
                Notification.target_role.in_(("worker", "admin")),
                Notification.notification_type == "LOW_STOCK_ALERT",
                Notification.related_entity_type == "component",
                Notification.related_entity_id.in_(id_batch),
                Notification.is_read.is_(False),
            )
        ).all()
        for notification in notifications:
            if notification.related_entity_id is not None and notification.target_role is not None:
                existing_by_key.setdefault(
                    (notification.related_entity_id, notification.target_role), notification
                )

    for component, inventory in low_stock:
        for role_name in ("worker", "admin"):
            key = (component.id, role_name)
            existing = existing_by_key.get(key)
            if existing is not None:
                existing.message = (
                    f"{component.component_code} ({component.name}) is low on stock: "
                    f"{inventory.available_stock} available "
                    f"(threshold: {component.minimum_stock_threshold})."
                )
                continue

            db.add(
                Notification(
                    target_role=role_name,
                    notification_type="LOW_STOCK_ALERT",
                    title=f"Low Stock Alert: {component.name}"[:160],
                    message=(
                        f"{component.component_code} has {inventory.available_stock} "
                        f"{component.unit_of_measurement} available "
                        f"(minimum threshold: {component.minimum_stock_threshold})."
                    ),
                    related_entity_type="component",
                    related_entity_id=component.id,
                )
            )


def commit_excel_import(
    db: Session,
    *,
    payload: ExcelImportConfirmRequest,
    admin_user: User,
    ip_address: str | None = None,
) -> ExcelImportConfirmResponse:
    """Apply confirmed valid rows transactionally with full audit and inventory ledger logging."""
    inserted = 0
    updated = 0
    skipped = 0
    errors: list[str] = []

    eligible_rows: list[tuple[ExcelImportRowPreview, int]] = []
    for row in payload.rows:
        if row.action in ("DUPLICATE", "INVALID", "SKIP_EXISTS", "SKIP_NOT_FOUND"):
            skipped += 1
            continue
        incoming_stock = row.incoming_stock
        if incoming_stock is None or incoming_stock < 0:
            errors.append(f"Row {row.row_number} ({row.component_code}): invalid stock.")
            skipped += 1
            continue

        eligible_rows.append((row, incoming_stock))

    # Lock and load all referenced components and inventory balances in bounded
    # batches. This replaces the per-row component and inventory SELECTs that
    # made large workbook imports overwhelm the Render instance.
    component_codes = list(dict.fromkeys(row.component_code for row, _ in eligible_rows))
    components_by_code: dict[str, Component] = {}
    for offset in range(0, len(component_codes), 500):
        code_batch = component_codes[offset : offset + 500]
        components = db.scalars(
            select(Component)
            .options(noload(Component.inventory))
            .where(Component.component_code.in_(code_batch))
            .with_for_update(of=Component)
        ).all()
        components_by_code.update((component.component_code, component) for component in components)

    inventories_by_component: dict[int, Inventory] = {}
    component_ids = [component.id for component in components_by_code.values()]
    for offset in range(0, len(component_ids), 500):
        id_batch = component_ids[offset : offset + 500]
        inventories = db.scalars(
            select(Inventory).where(Inventory.component_id.in_(id_batch)).with_for_update()
        ).all()
        inventories_by_component.update(
            (inventory.component_id, inventory) for inventory in inventories
        )
    for component in components_by_code.values():
        inventory = inventories_by_component.get(component.id)
        if inventory is not None:
            component.inventory = inventory

    touched_components: dict[str, tuple[Component, Inventory]] = {}

    for row, incoming_stock in eligible_rows:
        min_threshold = (
            row.minimum_stock_threshold if row.minimum_stock_threshold is not None else 5
        )
        existing = components_by_code.get(row.component_code)

        if row.action == "INSERT" and existing is None:
            comp = Component(
                component_code=row.component_code,
                part_number=row.part_number,
                sap_part_code=row.sap_part_code,
                new_part_code=row.new_part_code,
                name=row.name,
                category=row.category,
                machine_line=row.machine_line,
                description=row.description,
                unit_of_measurement=row.unit_of_measurement,
                storage_location=row.storage_location,
                supplier_details=row.supplier_details,
                minimum_stock_threshold=min_threshold,
                is_active=True,
                created_by=admin_user.id,
            )
            db.add(comp)
            inv = Inventory(
                component=comp,
                total_stock=0,
                available_stock=0,
                reserved_stock=0,
                version=1,
            )
            db.add(inv)
            comp.inventory = inv
            components_by_code[row.component_code] = comp

            if incoming_stock > 0:
                _record_import_stock_movement(
                    db,
                    component=comp,
                    inventory=inv,
                    actor=admin_user,
                    transaction_type="EXCEL_IMPORT_INSERT",
                    available_delta=incoming_stock,
                    reference_id=payload.filename,
                    reason=f"{payload.reason} (Row {row.row_number}: new component)",
                )
            touched_components[row.component_code] = (comp, inv)
            inserted += 1
        elif row.action in ("UPDATE", "INSERT") and existing is not None:
            if payload.import_mode == "insert_new_only":
                skipped += 1
                continue

            inv = existing.inventory
            if inv is None:
                inv = Inventory(
                    component=existing,
                    total_stock=0,
                    available_stock=0,
                    reserved_stock=0,
                    version=1,
                )
                db.add(inv)
                existing.inventory = inv

            if payload.import_mode == "upsert_merge":
                existing.name = row.name or existing.name
                existing.category = row.category or existing.category
                if row.machine_line:
                    existing.machine_line = row.machine_line
                if row.storage_location:
                    existing.storage_location = row.storage_location
                if row.supplier_details:
                    existing.supplier_details = row.supplier_details
                if row.minimum_stock_threshold is not None:
                    existing.minimum_stock_threshold = row.minimum_stock_threshold

            target_available = incoming_stock - inv.reserved_stock
            if target_available < 0:
                errors.append(
                    f"Row {row.row_number} ({row.component_code}): incoming total stock "
                    f"({incoming_stock}) is below reserved stock ({inv.reserved_stock})."
                )
                skipped += 1
                continue

            available_delta = target_available - inv.available_stock
            if available_delta != 0:
                _record_import_stock_movement(
                    db,
                    component=existing,
                    inventory=inv,
                    actor=admin_user,
                    transaction_type="EXCEL_IMPORT_UPDATE",
                    available_delta=available_delta,
                    reference_id=payload.filename,
                    reason=f"{payload.reason} (Row {row.row_number}: stock update)",
                )
            touched_components[row.component_code] = (existing, inv)
            updated += 1
        else:
            skipped += 1

    # One ORM flush assigns IDs and writes the staged components, balances, and
    # ledger entries before low-stock alerts are reconciled in a few batched queries.
    db.flush()
    _upsert_import_low_stock_alerts(db, list(touched_components.values()))

    record_audit_log(
        db,
        actor=admin_user,
        action="EXCEL_IMPORT_COMMIT",
        entity_type="inventory",
        entity_id=payload.filename,
        reason=payload.reason,
        details={
            "import_mode": payload.import_mode,
            "inserted_count": inserted,
            "updated_count": updated,
            "skipped_count": skipped,
        },
        ip_address=ip_address,
    )
    db.commit()
    if payload.notify_clients:
        realtime_manager.publish_from_sync(
            event_type="INVENTORY_IMPORT_COMPLETED",
            title="Inventory Import Completed",
            message=f"Imported {inserted} new and updated {updated} inventory components.",
            entity_type="inventory",
            data={
                "inserted_count": inserted,
                "updated_count": updated,
                "skipped_count": skipped,
            },
        )
    return ExcelImportConfirmResponse(
        inserted_count=inserted,
        updated_count=updated,
        skipped_count=skipped,
        errors=errors,
    )


def export_inventory_workbook(db: Session) -> bytes:
    """Export current inventory levels and component metadata to an XLSX workbook."""
    components = db.scalars(select(Component).order_by(Component.component_code.asc())).all()
    rows = []
    for c in components:
        inv = c.inventory
        rows.append(
            {
                "component_code": c.component_code,
                "name": c.name,
                "category": c.category,
                "machine_line": c.machine_line or "",
                "part_number": c.part_number or "",
                "sap_part_code": c.sap_part_code or "",
                "new_part_code": c.new_part_code or "",
                "unit_of_measurement": c.unit_of_measurement,
                "total_stock": inv.total_stock if inv else 0,
                "available_stock": inv.available_stock if inv else 0,
                "reserved_stock": inv.reserved_stock if inv else 0,
                "minimum_stock_threshold": c.minimum_stock_threshold,
                "low_stock_flag": (
                    "LOW_STOCK"
                    if (inv and inv.available_stock <= c.minimum_stock_threshold)
                    else "OK"
                ),
                "storage_location": c.storage_location or "",
                "supplier_details": c.supplier_details or "",
                "last_updated_at": (
                    inv.last_updated_at.isoformat() if inv else utcnow().isoformat()
                ),
            }
        )
    df = pd.DataFrame(rows)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Inventory")
    return buffer.getvalue()


def export_transactions_workbook(db: Session) -> bytes:
    """Export stock ledger transactions to a formatted XLSX workbook."""
    txs = db.scalars(
        select(InventoryTransaction).order_by(InventoryTransaction.created_at.desc())
    ).all()
    rows = [
        {
            "transaction_id": tx.id,
            "timestamp": tx.created_at.isoformat(),
            "component_code": tx.component.component_code,
            "component_name": tx.component.name,
            "transaction_type": tx.transaction_type,
            "order_number": tx.order.order_number if tx.order else "",
            "performed_by": tx.actor.full_name,
            "quantity_delta": tx.quantity_delta,
            "available_delta": tx.available_delta,
            "reserved_delta": tx.reserved_delta,
            "total_before": tx.total_before,
            "total_after": tx.total_after,
            "available_after": tx.available_after,
            "reserved_after": tx.reserved_after,
            "reference_id": tx.reference_id or "",
            "reason": tx.reason,
        }
        for tx in txs
    ]
    df = pd.DataFrame(rows)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Inventory_Transactions")
    return buffer.getvalue()
